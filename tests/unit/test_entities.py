from datetime import datetime

from analyst.memory.entities import EntityResolver
from analyst.models import Detection

T = datetime(2026, 6, 1, 9, 0)


def _det(**attrs):
    return Detection(label="vehicle", attrs=attrs, zone="main_gate")


def test_s01_one_entity_two_visits(run):
    result = run("s01_truck_twice")
    assert len(result.entities) == 1
    entity = result.entities[0]
    assert entity.visit_count == 2
    assert entity.label_text == "Blue Ford F150"
    assert len(result.visits) == 2


def test_s03_staff_car_is_known(run):
    entity = run("s03_known_staff").entities[0]
    assert entity.known and entity.label_text == "White Honda Civic"


def test_unknown_car_is_not_known(run):
    assert not run("s04_after_hours_vehicle").entities[0].known


def test_two_colours_two_entities():
    resolver = EntityResolver([], visit_gap_s=1800)
    a = resolver.resolve(_det(color="blue", make="Ford", model="F150"), T, "main_gate", "f1")
    b = resolver.resolve(_det(color="red", make="Ford", model="F150"), T, "main_gate", "f2")
    assert a.entity_id != b.entity_id and len(resolver.entities) == 2


def test_blue_truck_does_not_merge_with_blue_car():
    resolver = EntityResolver([], visit_gap_s=1800)
    truck = resolver.resolve(_det(color="blue", make="Ford", model="F150"), T, "main_gate", "f1")
    car = resolver.resolve(_det(color="blue", make="Honda", model="Civic"), T, "main_gate", "f2")
    assert truck.entity_id != car.entity_id


def test_makeless_vehicles_merge_on_overlapping_colour():
    resolver = EntityResolver([], visit_gap_s=1800)
    first = resolver.resolve(_det(color="dark red"), T, "main_gate", "f1")
    again = resolver.resolve(_det(color="red"), datetime(2026, 6, 1, 9, 0, 1), "main_gate", "f2")
    assert first.entity_id == again.entity_id and len(resolver.visits) == 1


def test_makeless_vehicles_with_different_colours_stay_apart():
    resolver = EntityResolver([], visit_gap_s=1800)
    red = resolver.resolve(_det(color="dark red"), T, "main_gate", "f1")
    black = resolver.resolve(_det(color="black"), T, "main_gate", "f2")
    assert red.entity_id != black.entity_id


def test_makeless_vehicle_does_not_merge_with_known_make():
    resolver = EntityResolver([], visit_gap_s=1800)
    ford = resolver.resolve(_det(color="blue", make="Ford"), T, "main_gate", "f1")
    plain = resolver.resolve(_det(color="blue"), T, "main_gate", "f2")
    assert ford.entity_id != plain.entity_id


def _person(**attrs):
    from analyst.models import Detection

    return Detection(label="person", attrs=attrs, zone="perimeter_fence")


def test_two_people_in_one_frame_are_two_entities_and_stay_two():
    resolver = EntityResolver([], visit_gap_s=1800)
    for second in range(3):
        ts = datetime(2026, 6, 1, 2, 0, second)
        for _ in range(2):
            resolver.resolve(_person(color="black"), ts, "perimeter_fence", f"f{second}", peers=2)
    assert len(resolver.entities) == 2


def test_two_unremarkable_people_are_two_entities_and_stay_two():
    resolver = EntityResolver([], visit_gap_s=1800)
    for second in range(3):
        ts = datetime(2026, 6, 1, 2, 0, second)
        for _ in range(2):
            resolver.resolve(_person(), ts, "perimeter_fence", f"f{second}", peers=2)
    assert len(resolver.entities) == 2


def test_exact_plate_is_decisive():
    resolver = EntityResolver([], visit_gap_s=1800)
    first = resolver.resolve(_det(plate="ABC123", color="blue", make="Ford"), T, "main_gate", "f1")
    again = resolver.resolve(_det(plate="abc123", color="green", make="Dodge"), T, "garage", "f2")
    assert first.entity_id == again.entity_id


def test_gap_closes_visit():
    resolver = EntityResolver([], visit_gap_s=1800)
    det = _det(color="blue", make="Ford", model="F150")
    resolver.resolve(det, T, "main_gate", "f1")
    resolver.resolve(det, datetime(2026, 6, 1, 9, 10), "main_gate", "f2")
    assert resolver.entities[0].visit_count == 1
    resolver.resolve(det, datetime(2026, 6, 1, 10, 30), "main_gate", "f3")
    assert resolver.entities[0].visit_count == 2