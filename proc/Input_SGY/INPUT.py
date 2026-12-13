"""Загрузка SEG-Y и конвертация в MDIO v1.

Модуль узла INPUT графа обработки: читает исходный SEG-Y файл, автоматически
определяет стандарт SEG-Y из бинарного заголовка и записывает результат в MDIO
формат (директория Zarr v3) по заданному пути.
"""

from __future__ import annotations

# import logging
from pathlib import Path

from mdio import segy_to_mdio
from mdio.builder.schemas.v1.units import TimeUnitEnum, TimeUnitModel
from mdio.builder.template_registry import get_template
from segy.schema import HeaderField, ScalarType
from segy.standards import get_segy_standard

# logger = logging.getLogger(__name__)

CONFIG_INPUT_NODE = {
    "directory": {
        "output_mdio_path": "/users/data/mdio",
        "input_segy_path": "/users/data/raw_data",
    },
    "sort": {"primary_key": "shot_point", "second_key": "channel", "third_key": None},
}

CONFIG_PROJ_INFO = {
    "data_template": {
        "2D": "StreamerShotGathers2D",
        "3D": "Seismic3DPostStackTemplate",
    },
    "domain": {
        "time": "TimeUnitModel",
        "depth": "LengthUnitEnum",
    },
}

INPUT_PATH = Path("/home/matvey/Seismic_processing/users/data/raw_data/F1000R1.SGY")
OUTPUT_PATH = Path("/home/matvey/Seismic_processing/users/data/data.mdio")

shot_trace_headers = [
    HeaderField(name="shot_point", byte=9, format=ScalarType.INT32),
    HeaderField(name="channel", byte=13, format=ScalarType.INT32),
]

rev1_segy_spec = get_segy_standard(1.0)
segy_spec = rev1_segy_spec.customize(trace_header_fields=shot_trace_headers)

mdio_template = get_template("StreamerShotGathers2D")

unit_ms = TimeUnitModel.model_validate({"time": TimeUnitEnum.MILLISECOND})
mdio_template.add_units({"time": unit_ms})


if __name__ == "__main__":
    segy_to_mdio(
        input_path=INPUT_PATH,
        output_path=OUTPUT_PATH,
        segy_spec=segy_spec,
        mdio_template=mdio_template,
        overwrite=True,
    )
