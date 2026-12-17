import json

import aprofiles as apro
import numpy as np
import pytest
import xarray as xr
from aprofiles.io import write_profiles


APRIORI_CONFIG = {
    "data": {"suaod550": 0.0166},
    "use_default": False,
    "attributes": {"default": {"lr": 50, "mec": None}, "date": "2026-12-02"},
    "path": "/config/aer_ifs.json",
}


# arrange test
@pytest.fixture
def profiles():
    path = "examples/data/E-PROFILE/L2_0-20000-001492_A20210909.nc"
    profiles = apro.reader.ReadProfiles(path).read()
    # subset time to make calculation quicker
    datetime1 = np.datetime64('2021-09-09T14:00:00')
    datetime2 = np.datetime64('2021-09-09T16:00:00')
    profiles.data.sel(time=slice(datetime1, datetime2))
    # data processing
    profiles.extrapolate_below(z=150, inplace=True)
    profiles.clouds(zmin=300, thr_noise=5, thr_clouds=4)
    profiles.foc(zmin_cloud=200)
    profiles.pbl(zmin=200, zmax=3000, under_clouds=True)
    profiles.inversion(
        apriori={"lr": 45.72, "mec": 3.2, "use_cfg": True, "cfg": APRIORI_CONFIG}
    )
    return profiles

# test class
def test_write(profiles, tmp_path):
    ifs_mass_concentration = profiles.data["mass_concentration:ifs"]
    assert ifs_mass_concentration.attrs["long_name"] == "Mass concentration"
    assert ifs_mass_concentration.attrs["units"] == "µg.m-3"
    assert ifs_mass_concentration.attrs["apriori_variable"] == "mec"
    assert ifs_mass_concentration.attrs["apriori_value"] == pytest.approx(3.2)
    assert ifs_mass_concentration.attrs["apriori_units"] == "m2.g-1"

    # call writing method
    write_profiles.write(profiles, tmp_path, verbose=False)
    path = tmp_path / "2021/09/09/AP_0-20000-0-01492-A-2021-09-09.nc"
    with xr.open_dataset(path) as ds:
        assert json.loads(ds.attrs["apriori_config"]) == APRIORI_CONFIG
        assert "cfg" not in ds.lidar_ratio.attrs
        assert ds.lidar_ratio.attrs["use_cfg"] == "True"
        assert float(ds.mec.sel(aer_type="ifs")) == pytest.approx(3.2)
        assert "mass_concentration" in ds
        assert not any(
            name.startswith("mass_concentration:") for name in ds.data_vars
        )
        assert ds.mass_concentration.attrs["long_name"] == "Mass concentration"
        assert ds.mass_concentration.attrs["units"] == "µg.m-3"
        assert ds.mass_concentration.attrs["apriori_variable"] == "mec"
        assert ds.mass_concentration.attrs["apriori_value"] == pytest.approx(3.2)
        assert ds.mass_concentration.attrs["apriori_units"] == "m2.g-1"
        np.testing.assert_allclose(
            ds.mass_concentration.values,
            profiles.data["mass_concentration:ifs"].sortby("time").values,
            equal_nan=True,
        )

