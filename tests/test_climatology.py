from datetime import datetime, timedelta

import numpy as np
import pytest
import xarray as xr

from aprofiles.cli.utils import climatology
from aprofiles.cli.utils.climatology import compute_climatology


def test_aerosol_filter_accepts_missing_cloud_amount(tmp_path):
    station_id = "0-620-3704-5480-C"
    today = datetime.today().strftime("%Y-%m-%d")
    times = np.datetime64(today, "ns") + np.arange(5) * np.timedelta64(1, "h")
    dataset = xr.Dataset(
        {
            "extinction": (("time", "altitude"), [[2.0], [4.0], [100.0], [100.0], [100.0]]),
            "aod": ("time", [2.0, 4.0, 100.0, 100.0, 100.0]),
            "lidar_ratio": ("time", [2.0, 4.0, 100.0, 100.0, 100.0]),
            "retrieval_scene": ("time", [0, 1, 1, 3, 3]),
            "cloud_amount": ("time", [0.0, np.nan, 1.0, np.nan, 0.0]),
            "scene": ("time", [0, 1, 1, 3, 3]),
            "mec": ("aer_type", [1.0]),
        },
        coords={"time": times, "altitude": [100.0]},
    )
    dataset.to_netcdf(tmp_path / f"AP_{station_id}-{today}.nc")

    compute_climatology(
        tmp_path, tmp_path, station_id, ["extinction"], ["aod", "lidar_ratio"], True, 90
    )

    with xr.open_dataset(tmp_path / "climato" / f"AP_{station_id}_clim.nc") as result:
        assert result.n_profiles.item() == 2
        assert result.extinction.item() == pytest.approx(3.0)
        assert result.aod.item() == pytest.approx(3.0)
        assert result.mec.sel(aer_type=0).item() == pytest.approx(1.0)


def test_daily_mec_is_independent_of_filter_and_merges_with_existing_climatology(tmp_path):
    station_id = "0-620-3704-5480-C"
    today = datetime.today().date()

    def write_day(days_ago, mec):
        date = today - timedelta(days=days_ago)
        times = np.datetime64(date, "ns") + np.arange(2) * np.timedelta64(1, "h")
        dataset = xr.Dataset(
            {
                "extinction": (("time", "altitude"), [[2.0], [4.0]]),
                "aod": ("time", [2.0, 4.0]),
                "lidar_ratio": ("time", [2.0, 4.0]),
                "retrieval_scene": ("time", [3, 3]),
                "cloud_amount": ("time", [1.0, 1.0]),
                "scene": ("time", [3, 3]),
            },
            coords={"time": times, "altitude": [100.0]},
        )
        dataset["mec"] = xr.DataArray(
            mec,
            dims=["aer_type"],
            coords={"aer_type": ["dust", "ifs"]},
            attrs={"units": "m2.g-1", "long_name": "Mass to Extinction Coefficient"},
        )
        dataset.to_netcdf(tmp_path / f"AP_{station_id}-{date}.nc")

    def compute():
        compute_climatology(
            tmp_path, tmp_path, station_id, ["extinction"], ["aod", "lidar_ratio"], True, 90
        )

    write_day(2, [1.0, 2.0])
    compute()
    clim_file = tmp_path / "climato" / f"AP_{station_id}_clim.nc"
    with xr.open_dataset(clim_file) as existing:
        old_daily = existing.drop_vars("mec").load()
    old_daily.to_netcdf(clim_file)
    write_day(1, [3.0, 4.0])
    write_day(0, [5.0, 6.0])
    compute()

    with xr.open_dataset(clim_file) as result:
        assert result.mec.dims == ("time", "aer_type")
        np.testing.assert_allclose(
            result.mec.sel(aer_type=["dust", "ifs"]).values,
            [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]],
        )
        assert result.mec.attrs["units"] == "m2.g-1"
        np.testing.assert_array_equal(result.n_profiles.values, [0, 0, 0])


def test_rebuild_uses_all_days_and_ignores_existing_climatology(tmp_path, monkeypatch):
    station_id = "0-620-3704-5480-C"
    today = datetime.today().date()
    old_day = today - timedelta(days=400)
    for date, altitude in [(old_day, 100.0), (today, 100.004)]:
        times = np.datetime64(date, "ns") + np.arange(2) * np.timedelta64(1, "h")
        xr.Dataset(
            {
                "extinction": (("time", "altitude"), [[2.0], [4.0]]),
                "aod": ("time", [2.0, 4.0]),
                "lidar_ratio": ("time", [2.0, 4.0]),
                "retrieval_scene": ("time", [0, 0]),
                "cloud_amount": ("time", [0.0, 0.0]),
                "scene": ("time", [0, 0]),
                "mec": ("aer_type", [1.0]),
            },
            coords={"time": times, "altitude": [altitude]},
        ).to_netcdf(tmp_path / f"AP_{station_id}-{date}.nc")

    clim_file = tmp_path / "climato" / f"AP_{station_id}_clim.nc"
    clim_file.parent.mkdir()
    xr.Dataset(
        {"extinction": (("time", "altitude"), [[9.0]])},
        coords={"time": [np.datetime64("2000-01-01", "ns")], "altitude": [100.004]},
    ).to_netcdf(clim_file)

    # one file per batch
    monkeypatch.setattr(climatology, "REBUILD_BATCH_SIZE", 1)
    compute_climatology(
        tmp_path, tmp_path, station_id, ["extinction"], ["aod", "lidar_ratio"], True, 90,
        rebuild=True,
    )

    with xr.open_dataset(clim_file) as result:
        assert [str(t)[:10] for t in result.time.values] == [str(old_day), str(today)]
        assert result.altitude.values.tolist() == [100.0]
        np.testing.assert_allclose(result.extinction.values, [[3.0], [3.0]])


def test_cli_uses_external_stations_list(tmp_path, monkeypatch):
    import json

    from typer.testing import CliRunner

    from aprofiles.cli.apro import app

    stations_file = tmp_path / "stations.json"
    stations_file.write_text(json.dumps(["0-20000-0-01492-A", "0-20008-0-UGR-A"]))
    processed = []
    monkeypatch.setattr(
        climatology,
        "compute_climatology",
        lambda path_in, path_out, station_id, **kwargs: processed.append(station_id),
    )

    result = CliRunner().invoke(
        app,
        [
            "climatology",
            "--stations", str(stations_file),
            "--path-in", str(tmp_path),
            "--path-out", str(tmp_path),
            "--no-progress-bar",
        ],
    )

    assert result.exit_code == 0, result.output
    assert processed == ["0-20000-0-01492-A", "0-20008-0-UGR-A"]


@pytest.mark.parametrize(
    "filename",
    ["L2_0-20008-0-UGR_A20231107.nc", "AP_0-20008-0-UGR-A-2023-11-07.nc"],
)
def test_station_id_from_filename(filename):
    from aprofiles.cli.utils.config import station_id_from_filename

    assert station_id_from_filename(f"data/2023/11/07/{filename}") == "0-20008-0-UGR-A"
