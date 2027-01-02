from rst import cross_streets as C

LINES = [  # Main St from node 1 to 4, with a loop over 9 between 2 and 3; First, Second and Third cross it
    (1, "MAIN", "MAIN ST", 1, 2, 100.0), (2, "MAIN", "MAIN ST", 2, 3, 100.0), (3, "MAIN", "MAIN ST", 3, 4, 100.0), (4, "MAIN", "MAIN ST", 2, 9, 80.0), (5, "MAIN", "MAIN ST", 9, 3, 80.0),
    (6, "FIRST", "FIRST AVE", 1, 20, 50.0), (7, "SECOND", "SECOND AVE", 3, 21, 50.0), (8, "THIRD", "THIRD WAY", 4, 22, 50.0)]
NET = [(*x, True) for x in LINES]


def test_a_section_is_the_shortest_way_between_two_cross_streets():
    assert C.place([(1, "Main St", "First to Third")], NET) == {1: [1, 2, 3]}
    assert C.place([(1, "Main Street", "Third Wy to Second Av")], NET) == {1: [3]}


def test_what_is_not_found_gets_no_row():
    rows = [(1, "Main St", "First to City Limits"), (2, "Main Dr", "First to Third"), (3, "Main St", "n/o Third"), (4, "Main St", "First to First"), (5, "First Av", "Main to Third")]
    assert C.place(rows, NET) == {}


def test_names():
    assert C.plain("Watt Av.") == "WATT AVE" and C.plain("Alta Arden Expwy") == "ALTA ARDEN EXPY" and C.plain(" ") == ""


def test_the_same_names_in_another_town():
    town = [(n + 10, name, full, a + 100, b + 100, m) for n, name, full, a, b, m in LINES]
    assert C.place([(1, "Main St", "First to Third")], NET + [(*x, True) for x in town]) == {}
    assert C.place([(1, "Main St", "First to Third")], NET + [(*x, False) for x in town]) == {1: [1, 2, 3]}
