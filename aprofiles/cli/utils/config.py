# @author Augustin Mortier
# @desc A-Profiles - Read config file

import json
from pathlib import Path


def read():
    # read alc_parameters files
    with open(Path(Path(__file__).parent, '..', 'config', 'cfg.json')) as json_file:
        return json.load(json_file)


def read_stations(path):
    """Read a JSON list of station ids (`<wigos_station_id>-<instrument_id>`)."""
    with open(path) as json_file:
        stations = json.load(json_file)
    if not isinstance(stations, list) or not all(isinstance(s, str) for s in stations):
        raise ValueError(f"{path} must contain a JSON list of station ids.")
    return stations


def station_id_from_filename(path):
    """Station id (`<wigos_station_id>-<instrument_id>`) from an E-PROFILE L2 or an AP file name.

    - L2_<wigos_station_id>_<instrument_id><yyyymmdd>.nc
    - AP_<wigos_station_id>-<instrument_id>-<yyyy-mm-dd>.nc
    """
    name = Path(path).name
    if name.startswith("L2_"):
        wigos_station_id, rest = name[3:].rsplit(".", 1)[0].rsplit("_", 1)
        return f"{wigos_station_id}-{rest[:-8]}"
    if name.startswith("AP_"):
        return "-".join(name[3:].split("-", 5)[:5])
    return None
