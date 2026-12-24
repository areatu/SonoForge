"""Organ volumes from three linear dimensions (general ultrasound).

The owner's rule for non-cardiac studies: a volume is measured the way ordinary
ultrasound scanners do it — three orthogonal dimensions and an ellipsoid
coefficient.  The coefficient is organ-specific, so it lives here rather than
in one formula used for every organ:

* thyroid lobes — 0.479 (Brunn's coefficient, the one thyroid volume
  references are built on);
* kidney, urinary bladder and the generic «объём по трём измерениям» tool —
  0.523 (the ellipsoid constant, ``π / 6``).

Dimensions enter in millimetres (the application's default linear unit) and the
result is millilitres: ``1 mL = 1000 mm³``.  The module is pure domain — no Qt,
no report vocabulary — so the report, the panel and the tests share one formula.
:func:`derived_volumes` is the one place that decides *which* calipers make a
volume; the report and the on-image results both print what it returns.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence

from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.domain.models.measurements import DerivedVolume

#: Ellipsoid coefficient ``π / 6``; kidney, bladder and the generic organ tool.
VOLUME_COEFFICIENT_ELLIPSOID = 0.523
#: Brunn's coefficient of thyroid lobe volume.
VOLUME_COEFFICIENT_THYROID = 0.479
#: Cubic millimetres in one millilitre.
MM3_PER_ML = 1000.0


def volume_ml(dimensions_mm: Sequence[float], *, coefficient: float) -> float | None:
    """Ellipsoid volume of three dimensions in millimetres, in millilitres.

    ``None`` when the caller does not have all three dimensions (an unfilled
    triplet must not read as a zero volume).
    """
    if len(dimensions_mm) != 3:
        raise ValueError(f"exactly three dimensions are required, got {len(dimensions_mm)}")
    values = tuple(float(value) for value in dimensions_mm)
    if any(value <= 0.0 for value in values):
        return None
    return coefficient * values[0] * values[1] * values[2] / MM3_PER_ML


def bladder_volume_ml(length_mm: float, width_mm: float, depth_mm: float) -> float | None:
    """Urinary bladder volume: ellipsoid over length, width and depth."""
    return volume_ml((length_mm, width_mm, depth_mm), coefficient=VOLUME_COEFFICIENT_ELLIPSOID)


def thyroid_lobe_volume_ml(length_mm: float, width_mm: float, thickness_mm: float) -> float | None:
    """Volume of one thyroid lobe: Brunn's formula over sagittal, width and AP."""
    return volume_ml((length_mm, width_mm, thickness_mm), coefficient=VOLUME_COEFFICIENT_THYROID)


def organ_volume_ml(first_mm: float, second_mm: float, third_mm: float) -> float | None:
    """Generic «объём по трём измерениям» of a non-cardiac organ (ellipsoid)."""
    return volume_ml(
        (first_mm, second_mm, third_mm),
        coefficient=VOLUME_COEFFICIENT_ELLIPSOID,
    )


#: The three caliper labels of the general organ-volume tool, in the order the
#: physician measures them.
ORGAN_VOLUME_LABELS: tuple[str, str, str] = ("ORGAN-VOL-1", "ORGAN-VOL-2", "ORGAN-VOL-3")


def next_organ_volume_label(labels: Sequence[str | None]) -> str:
    """The next dimension of a «объём по трём измерениям» sequence.

    The three dimensions are *independent* calipers — a length, a width and a
    depth of one organ — so the sequence must not chain the next segment to the
    end of the previous one.  They are also usually taken on different frames
    and often on different clips of the study, so the sequence continues where
    the study left it instead of where the viewer is: press the button again on
    another frame and the third caliper completes the triplet.

    ``labels`` are the labels of the organ-volume calipers the study already
    has, in acquisition order.  The complete triplets are consumed front to
    back; whatever is left of a started triplet names the next dimension, and a
    finished triplet (or no measurer at all) starts again at the first one.
    """
    values = [str(label) for label in labels if label is not None]
    pending = 0
    for label in values:
        if label == ORGAN_VOLUME_LABELS[pending]:
            pending += 1
            if pending == len(ORGAN_VOLUME_LABELS):
                pending = 0
        elif label == ORGAN_VOLUME_LABELS[0]:
            # An empty slot re-measured before the triplet was finished: the
            # earlier attempt is abandoned, this one starts a fresh triplet.
            pending = 1
        # Any other caliper is not part of a triplet and says nothing about it.
    return ORGAN_VOLUME_LABELS[pending]


def organ_volume_remaining_labels(labels: Sequence[str | None]) -> tuple[str, ...]:
    """The dimensions of the current triplet that still have to be measured.

    The button arms exactly these labels, so re-pressing it after the first
    dimension on one frame continues with the second on the next one instead of
    starting a second triplet.  A finished triplet returns all three labels.
    """
    next_label = next_organ_volume_label(labels)
    start = ORGAN_VOLUME_LABELS.index(next_label)
    return ORGAN_VOLUME_LABELS[start:]


#: The three calipers of each thyroid lobe (height, width, thickness).
_THYROID_LOBES: tuple[tuple[str, tuple[str, str, str]], ...] = (
    ("thyroid.r_volume", ("TH-R-H", "TH-R-W", "TH-R-TH")),
    ("thyroid.l_volume", ("TH-L-H", "TH-L-W", "TH-L-TH")),
)


def derived_volumes(measurements: Iterable[LinearMeasurement]) -> tuple[DerivedVolume, ...]:
    """Every volume the calipers add up to, in the order the report prints them.

    * the bladder (length × width × depth) and each thyroid lobe, plus the total
      thyroid volume once both lobes are complete; a re-measured dimension
      counts with its latest caliper;
    * each run of three consecutive ``ORGAN-VOL-1/2/3`` calipers of the generic
      tool — ``measurements`` must be in acquisition order for that.

    Only calibrated calipers can produce a volume: pixel lengths are not
    millimetres and a guessed scale must not become a printed millilitre.
    """
    items = tuple(measurements)
    by_label = {item.label: item for item in items if item.millimeter_length is not None}
    # «Высота» is the old name of the third bladder dimension; documents that
    # measured it still get their volume instead of a silent gap.
    bladder = ("BL-L", "BL-W", "BL-D" if "BL-D" in by_label else "BL-H")
    volumes = [_labelled_volume("bladder.volume", by_label, bladder, bladder_volume_ml)]
    lobes = [
        _labelled_volume(measurement_id, by_label, labels, thyroid_lobe_volume_ml)
        for measurement_id, labels in _THYROID_LOBES
    ]
    volumes += lobes
    complete = [lobe for lobe in lobes if lobe is not None]
    if len(complete) == len(_THYROID_LOBES):
        sources = tuple(source for lobe in complete for source in lobe.sources)
        volumes.append(DerivedVolume("thyroid.volume", sum(lobe.volume_ml for lobe in complete), sources))
    volumes += [_volume_of("organ.volume", triplet, organ_volume_ml) for triplet in _organ_volume_triplets(items)]
    return tuple(volume for volume in volumes if volume is not None)


def derived_volumes_of_clip(
    measurements: Sequence[LinearMeasurement], sop_instance_uid: str
) -> tuple[DerivedVolume, ...]:
    """The volumes of a study that at least one caliper of this clip belongs to.

    The dimensions of one organ are often taken on different clips, so a volume
    is derived from the whole study and shown on every clip that contributed to
    it.  A dimension this clip has itself wins over a repeat on another clip:
    the number has to match the calipers drawn next to it.
    """
    own = tuple(item for item in measurements if item.sop_instance_uid == sop_instance_uid)
    labelled = derived_volumes((*(item for item in measurements if item.sop_instance_uid != sop_instance_uid), *own))
    volumes = (
        *(volume for volume in labelled if volume.measurement_id != "organ.volume"),
        # The generic triplets are runs of the acquisition order: never reorder.
        *(volume for volume in derived_volumes(measurements) if volume.measurement_id == "organ.volume"),
    )
    return tuple(
        volume for volume in volumes if any(source.sop_instance_uid == sop_instance_uid for source in volume.sources)
    )


def _labelled_volume(
    measurement_id: str,
    by_label: Mapping[str, LinearMeasurement],
    labels: tuple[str, str, str],
    formula: Callable[[float, float, float], float | None],
) -> DerivedVolume | None:
    if any(label not in by_label for label in labels):
        return None
    return _volume_of(measurement_id, tuple(by_label[label] for label in labels), formula)


def _volume_of(
    measurement_id: str,
    sources: tuple[LinearMeasurement, ...],
    formula: Callable[[float, float, float], float | None],
) -> DerivedVolume | None:
    first, second, third = (source.millimeter_length or 0.0 for source in sources)
    volume = formula(first, second, third)
    return None if volume is None else DerivedVolume(measurement_id, volume, sources)


def _organ_volume_triplets(items: Iterable[LinearMeasurement]) -> list[tuple[LinearMeasurement, ...]]:
    """Three consecutive ``ORGAN-VOL-1/2/3`` calipers each.

    A caliper out of sequence breaks the triplet; a new first dimension always
    starts one, and calipers of other tools in between do not matter.
    """
    triplets: list[tuple[LinearMeasurement, ...]] = []
    current: list[LinearMeasurement] = []
    for item in items:
        if not item.label.startswith("ORGAN-VOL-"):
            continue
        if item.label == ORGAN_VOLUME_LABELS[0]:
            current = [item]
        elif current and item.label == ORGAN_VOLUME_LABELS[len(current)]:
            current.append(item)
        else:
            current = []
        if len(current) == len(ORGAN_VOLUME_LABELS):
            triplets.append(tuple(current))
            current = []
    return triplets
