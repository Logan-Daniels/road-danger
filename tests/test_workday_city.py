"""Reading Statistik Austria's commuter pages, where spaces separate both thousands and columns."""
from pipeline.common.workday_city import _firsts


def test_firsts_offers_every_reading_of_a_line():
    # "938 544 261 377" is 938,544 workers and 261,377 students; the parser offers each possible first number,
    # and the caller keeps the reading that makes residents, minus out-commuters, plus in-commuters add up
    assert _firsts("938 544 261 377") == [938, 938544, 938544261, 938544261377]


def test_firsts_stops_at_a_group_that_cannot_continue_a_number():
    assert _firsts("111 843 6 827") == [111, 111843]
