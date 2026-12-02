from datetime import datetime

import numpy as np
import pytest
import xarray as xr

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
