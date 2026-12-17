import numpy as np
import pandas as pd
import xarray as xr

from aprofiles.cli.utils import l2b


def _ap_dataset(aer_types, mecs):
    return xr.Dataset(
        {
            "extinction": (("time", "altitude"), np.array([[0.1, 0.2], [0.3, np.nan]])),
            "mec": xr.DataArray(mecs, dims="aer_type", attrs={"wavelength": 1064.0}),
            "mass_concentration": (
                ("time", "altitude"),
                np.array([[11.0, 22.0], [33.0, np.nan]]),
                {
                    "long_name": "Mass concentration",
                    "units": "µg.m-3",
                    "apriori_variable": "mec",
                    "apriori_value": 2.0,
                    "apriori_units": "m2.g-1",
                },
            ),
        },
        coords={
            "time": pd.date_range("2026-12-11", periods=2, freq="5min"),
            "altitude": [100.0, 200.0],
            "aer_type": aer_types,
        },
        attrs={"wigos_station_id": "0-20000-0-00000", "instrument_id": "A"},
    )


def test_make_files_preserves_mass_concentration(tmp_path, monkeypatch):
    # make_files writes a temporary file in the working directory before renaming it
    monkeypatch.chdir(tmp_path)
    path_in = tmp_path / "in"
    path_out = tmp_path / "out"
    path_in.mkdir()
    path_out.mkdir()
    _ap_dataset(["dust", "ifs"], [0.5, 2.0]).to_netcdf(path_in / "AP_test.nc")

    l2b.make_files(path_in, path_out, time_steps=6, progress_bar=False)

    (out_file,) = list(path_out.glob("L2B_*.nc"))
    with xr.open_dataset(out_file) as ds:
        mass_conc = ds.mass_concentration
        np.testing.assert_allclose(mass_conc.values, [[11.0, 22.0], [33.0, np.nan]])
        assert mass_conc.attrs["long_name"] == "Mass concentration"
        assert mass_conc.attrs["units"] == "µg.m-3"
        assert mass_conc.attrs["apriori_variable"] == "mec"
        assert mass_conc.attrs["apriori_value"] == 2.0
        assert mass_conc.attrs["apriori_units"] == "m2.g-1"
