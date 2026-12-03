# @author Augustin Mortier
# @desc A-Profiles - Code for creating climatology json file to be used in V-Profiles

from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
import os
import numpy as np
import xarray as xr


ALTITUDE_DECIMALS = 2
# levels closer than this fraction of the vertical step are considered identical
ALTITUDE_REL_TOL = 0.1
# number of daily files loaded at once when rebuilding the climatology
REBUILD_BATCH_SIZE = 30


def _dedupe_levels(altitude, rel_tol=ALTITUDE_REL_TOL):
    """Drop levels lying within the tolerance of the previously kept level."""
    altitude = np.unique(np.asarray(altitude, dtype=float))
    if altitude.size < 2:
        return altitude
    # the vertical step dominates the spacing; near-duplicates are much smaller
    tol = rel_tol * np.max(np.diff(altitude))
    kept = [altitude[0]]
    for z in altitude[1:]:
        if z - kept[-1] > tol:
            kept.append(z)
    return np.array(kept)


def get_reference_altitude(files, decimals=ALTITUDE_DECIMALS):
    """Rounded altitude grid of the first available dataset among `files`."""
    for file in files:
        try:
            with xr.open_dataset(file) as ds:
                if "altitude" in ds.coords:
                    return _dedupe_levels(np.round(ds["altitude"].values, decimals))
        except Exception:
            continue
    return None


def regularize_altitude(
    ds, ref_altitude=None, decimals=ALTITUDE_DECIMALS, rel_tol=ALTITUDE_REL_TOL
):
    """Snap the altitude coordinate onto a reference grid.

    Consecutive files may have slightly different altitudes because of floating
    point precision (e.g. 322.95605 vs 322.95654). Altitudes are rounded, and those
    lying within `rel_tol` times the vertical step of a reference level are
    replaced by that level. Levels outside the reference grid keep their rounded
    value.
    """
    if "altitude" not in ds.coords or ds.sizes.get("altitude", 0) < 1:
        return ds

    altitude = ds["altitude"].values.astype(float)
    new_altitude = np.round(altitude, decimals)

    if ref_altitude is not None and len(ref_altitude) > 1:
        ref = np.asarray(ref_altitude, dtype=float)
        tol = rel_tol * np.median(np.diff(ref))
        idx = np.clip(np.searchsorted(ref, altitude), 1, ref.size - 1)
        nearest = np.where(
            np.abs(altitude - ref[idx - 1]) <= np.abs(altitude - ref[idx]),
            idx - 1,
            idx,
        )
        close = np.abs(altitude - ref[nearest]) <= tol
        new_altitude = np.where(close, ref[nearest], new_altitude)

    ds = ds.assign_coords(
        altitude=("altitude", new_altitude, ds["altitude"].attrs)
    )

    # a grid built from slightly shifted altitudes (e.g. an outer-joined climatology)
    # collapses into duplicate levels: merge them, keeping the first valid value
    if np.unique(new_altitude).size != new_altitude.size:
        alt_vars = [v for v in ds.data_vars if "altitude" in ds[v].dims]
        merged = ds[alt_vars].groupby("altitude").first(skipna=True, keep_attrs=True)
        merged = merged.transpose(*ds.dims, missing_dims="ignore")
        ds = xr.merge(
            [ds.drop_vars(alt_vars).drop_duplicates("altitude"), merged],
            combine_attrs="override",
        )
        ds["altitude"].attrs = merged["altitude"].attrs

    return ds


def _daily_means(files, vars, preprocess, aerosols_only):
    """Daily means (and number of profiles) computed from raw AP files."""
    with xr.open_mfdataset(
        files,
        parallel=False,
        decode_times=True,
        chunks=-1,
        concat_dim="time",
        join="outer",
        data_vars=vars,
        coords="minimal",
        combine="nested",
        compat="override",
        preprocess=preprocess,
    ) as raw:
        ds = raw[vars].load()

    ds = ds.sortby("time").drop_duplicates("time", keep="last")

    daily_mec = ds.mec.resample(time="D").first(keep_attrs=True)
    ds = ds.drop_vars("mec")

    # aerosol filtering
    if aerosols_only:
        mask = (ds.retrieval_scene <= 1) & (
            (ds.cloud_amount == 0) | ds.cloud_amount.isnull()
        )
        ds = ds.where(mask, drop=False)

    daily = ds.resample(time="D").mean(skipna=True)

    n_profiles = ds.scene.resample(time="D").count().fillna(0).astype(np.int32)
    n_profiles.attrs = {
        "long_name": "Number of profiles",
        "description": "Number of profiles used to compute the daily mean",
    }

    daily["n_profiles"] = n_profiles
    daily["mec"] = daily_mec
    return daily.compute()


def compute_climatology(
    path_in,
    path_out,
    station_id,
    season_variables,
    all_variables,
    aerosols_only,
    n_days,
    rebuild=False,
):
    # ------------------------------------------------------------------
    # paths
    # ------------------------------------------------------------------
    clim_path = Path(path_out, "climato")
    clim_path.mkdir(parents=True, exist_ok=True)

    clim_file = clim_path / f"AP_{station_id}_clim.nc"
    # when rebuilding, the existing climatology is neither used as reference nor merged
    use_existing = clim_file.exists() and not rebuild

    # ------------------------------------------------------------------
    # discover files (all available ones when rebuilding)
    # ------------------------------------------------------------------
    cutoff_dt = datetime.today() - timedelta(days=n_days)
    cutoff = "" if rebuild else cutoff_dt.strftime("%Y%m%d")

    station_files = []

    for root, _, files in os.walk(path_in, followlinks=True):
        for file in files:
            if station_id not in file or not file.endswith(".nc"):
                continue

            try:
                file_yyyymmdd = file.split(f"AP_{station_id}-")[1].split(".nc")[0]
                file_date = datetime.strptime(file_yyyymmdd, "%Y-%m-%d").strftime("%Y%m%d")
            except Exception:
                continue

            if file_date >= cutoff:
                station_files.append(os.path.join(root, file))

    station_files = sorted(station_files)

    if not station_files:
        return

    try:
        vars = (
            season_variables
            + all_variables
            + ["retrieval_scene", "cloud_amount", "scene", "mec"]
        )

        # ------------------------------------------------------------------
        # reference vertical grid: first available day (rounded altitudes)
        # ------------------------------------------------------------------
        ref_files = ([clim_file] if use_existing else []) + station_files
        ref_altitude = get_reference_altitude(ref_files)
        snap_altitude = partial(regularize_altitude, ref_altitude=ref_altitude)

        # ------------------------------------------------------------------
        # build NEW daily climatology (from raw data only)
        # rebuilding may involve years of data: process files in batches
        # ------------------------------------------------------------------
        batch_size = REBUILD_BATCH_SIZE if rebuild else len(station_files)
        new_daily = xr.concat(
            [
                _daily_means(
                    station_files[i : i + batch_size], vars, snap_altitude, aerosols_only
                )
                for i in range(0, len(station_files), batch_size)
            ],
            dim="time",
            join="outer",
        )
        new_daily = new_daily.sortby("time").drop_duplicates("time", keep="last")

        # ------------------------------------------------------------------
        # merge with existing climatology (if any)
        # ------------------------------------------------------------------
        if use_existing:
            with xr.open_dataset(clim_file) as old_daily:
                old_daily = snap_altitude(old_daily.load())

            Dds = xr.concat([old_daily, new_daily], dim="time")
            Dds = Dds.sortby("time").drop_duplicates("time", keep="last")
        else:
            Dds = new_daily

        # ------------------------------------------------------------------
        # metadata
        # ------------------------------------------------------------------
        Dds.attrs["n_days"] = np.int32(Dds.sizes["time"])
        Dds.attrs["since"] = str(Dds.time.values[0]).split("T")[0]
        Dds.attrs["today"] = datetime.today().strftime("%Y-%m-%d")

        # ------------------------------------------------------------------
        # write output
        # ------------------------------------------------------------------
        Dds.to_netcdf(clim_file)
        # close datasets
        Dds.close()

    except Exception as e:
        print(f"Error encountered with {station_id}: {e}")