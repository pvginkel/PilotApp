"""The tables that a piece of SQL names (app/utils/named_tables.py): each by its
place, whatever the statement, and no word of a value, a comment or a column."""

import pytest

from app.utils.named_tables import named_tables


@pytest.mark.parametrize(
    ("sql", "tables"),
    [
        ("SELECT trees.id FROM trees WHERE trees.id = 1", {"trees"}),
        ("select id from trees", {"trees"}),
        (
            "SELECT 1 FROM trees, park.benches AS b WHERE true",
            {"trees", "park.benches"},
        ),
        ('SELECT 1 FROM "park"."benches"', {"park.benches"}),
        (
            "SELECT 1 FROM trees LEFT OUTER JOIN birds ON birds.tree = trees.id,"
            " LATERAL (SELECT 1 FROM nests) AS n, paths",
            {"trees", "birds", "nests", "paths"},
        ),
        (
            "SELECT (SELECT max(id) FROM birds), trees.id FROM trees"
            " WHERE EXISTS (SELECT 1 FROM nests)",
            {"birds", "trees", "nests"},
        ),
        ("INSERT INTO trees (birds, id) VALUES (1, 2)", {"trees"}),
        ("INSERT INTO trees (id) SELECT id FROM birds", {"trees", "birds"}),
        (
            "INSERT INTO trees (id) VALUES (1) ON CONFLICT (id, kind)"
            " DO UPDATE SET id = excluded.id RETURNING birds, nests",
            {"trees"},
        ),
        ("UPDATE trees SET id = 1, birds = 2", {"trees"}),
        ("UPDATE trees SET id = 1 FROM birds WHERE true", {"trees", "birds"}),
        ("DELETE FROM ONLY trees USING birds, nests", {"trees", "birds", "nests"}),
        ("SELECT id FROM trees FOR UPDATE", {"trees"}),
        ("LOCK TABLE trees IN SHARE MODE", {"trees"}),
        ("DROP TABLE IF EXISTS park.benches", {"park.benches"}),
        ("TRUNCATE trees, birds CASCADE", {"trees", "birds"}),
        (
            "CREATE TABLE trees (park text REFERENCES park.benches (id), birds int)",
            {"trees", "park.benches"},
        ),
        (
            "SELECT 'cut from birds' /* from nests */ -- from paths\n FROM trees",
            {"trees"},
        ),
        ("SELECT birds, nests ORDER BY paths", set()),
        ("JOIN birds ON", {"birds"}),
    ],
)
def test_each_table_is_found_by_its_place(sql: str, tables: set[str]) -> None:
    found = {".".join(filter(None, table)) for table in named_tables(sql)}

    assert found == tables
