#!/usr/bin/env python3
import csv
from argparse import ArgumentParser
from math import isnan
from pathlib import Path
from pprint import pprint
from typing import NamedTuple, Optional

import bioio
import numpy as np

from utils import find_channels_csv, is_false

threshold_low_col_names = [
    "threshold low",
    "minimum_threshold",
]
threshold_high_col_name = "threshold"
channel_id_columns = ["channel_id", "channel id"]
usable_col_name = "use channel in analysis"


class ClipData(NamedTuple):
    low: dict[str, float]
    high: dict[str, float]
    use: dict[str, bool]


def get_column_name(
    r: csv.DictReader,
    column_possibilities: list[str],
    required: bool = True,
) -> Optional[str]:
    field_name_set = set(r.fieldnames)
    for column_possibility in column_possibilities:
        if column_possibility in field_name_set:
            return column_possibility
    if not required:
        return
    message_pieces = ["Couldn't find column in CSV metadata. Tried:"]
    message_pieces.extend(f"\t{c}" for c in column_possibilities)
    raise KeyError("\n".join(message_pieces))


def parse_channel_thresholds(channels_csv: Path) -> ClipData:
    thresholds_low = {}
    thresholds_high = {}
    use = {}
    with open(channels_csv, newline="", encoding="utf-8-sig") as f:
        r = csv.DictReader(f)
        channel_id_column = get_column_name(r, channel_id_columns)
        threshold_low_column = get_column_name(r, threshold_low_col_names, required=False)
        for line in r:
            channel = line[channel_id_column]
            if threshold_low_column is not None:
                try:
                    if not isnan(threshold_low := float(line[threshold_low_column] or "nan")):
                        thresholds_low[channel] = threshold_low
                except ValueError:
                    # if we fail to parse, we know the column is present
                    print(
                        "Skipping value",
                        line[threshold_low_column],
                        "for column",
                        threshold_low_column,
                    )
            try:
                if not isnan(
                    threshold_high := float(line.get(threshold_high_col_name, "nan") or "nan")
                ):
                    thresholds_high[channel] = threshold_high
            except ValueError:
                # if we fail to parse, we know the column is present
                # TODO: deduplicate between low and high thresholds
                print(
                    "Skipping value",
                    line[threshold_high_col_name],
                    "for column",
                    threshold_high_col_name,
                )
            # "not is_false" instead of "is_true" so the default is to use a column
            # whatever is in there, as long as it isn't "false" or "no" or "0"
            usable = not is_false(line.get(usable_col_name, ""))
            use[channel] = usable
    print("Thresholds, low:")
    pprint(thresholds_low)
    print("Thresholds, high:")
    pprint(thresholds_high)
    return ClipData(low=thresholds_low, high=thresholds_high, use=use)


def main(ome_tiff_file: Path, dataset_dir: Path):
    image = bioio.BioImage(ome_tiff_file)
    channels_csv = find_channels_csv(dataset_dir)
    clip_data = parse_channel_thresholds(channels_csv)
    # list of 2D arrays of pixel data, to be np.stack'd later
    usable_pixel_data = []
    # channel names after dropping those not to be used
    usable_channel_names = []
    for i, channel_name in enumerate(image.channel_names):
        usable = clip_data.use.get(channel_name, True)
        if not usable:
            print("Omitting channel", channel_name, "marked 'do not use'")
            continue
        min_value = clip_data.low.get(channel_name)
        max_value = clip_data.high.get(channel_name)
        print("Thresholding channel", channel_name, "with min", min_value, "and max", max_value)
        channel_data = image.data[:, i, :, :, :].squeeze().copy()
        # Different semantics for lower and upper thresholds, so no usage
        # of something like `np.clip` with both values
        if min_value is not None:
            channel_data[channel_data < min_value] = 0
        if max_value is not None:
            channel_data[channel_data > max_value] = max_value
        usable_pixel_data.append(channel_data)
        usable_channel_names.append(channel_name)
    image_new = bioio.BioImage(
        np.stack(usable_pixel_data),
        channel_names=usable_channel_names,
        dim_order="CYX",
        physical_pixel_sizes=image.physical_pixel_sizes,
    )
    image_new.save(ome_tiff_file.name)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("ome_tiff_file", type=Path)
    p.add_argument("dataset_dir", type=Path)
    args = p.parse_args()

    main(args.ome_tiff_file, args.dataset_dir)
