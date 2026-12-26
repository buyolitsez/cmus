#!/usr/bin/env python3
"""wrong_tags() in contrib/cmus_b2.py finds the tags that would look wrong and leaves real names and versions alone.
The names are from the library."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "contrib"))
from cmus_b2 import album_name, wrong_tags  # noqa: E402

for name, right in {
    "1987 - Лечебница (вариант 2) (2016, Bull Terrier Records)": "Лечебница (вариант 2)",
    "Паралич [2008. Rebel Records] (RRRCD 049)": "Паралич",
    "Scheherazade And Other Stories [2014 Audio Fidelity SACD AFZ 183]": "Scheherazade And Other Stories",
    "The Snow Goose (2014 Remastered)": "The Snow Goose",
    "Soundtracks [1989, spoon CD 005]": "Soundtracks",
    "- Apollo [Atmospheres & Soundtracks]": "Apollo [Atmospheres & Soundtracks]",
    "Camel - Mirage [FLAC] (320 kbps)": "Mirage",
    "[1974] Mirage FLAC": "Mirage",
}.items():
    assert album_name(name, "Camel") == right, (name, album_name(name, "Camel"))
for name in ("Substance 1987", "1915-1918", "1991", "1989 (Taylor's Version)", "Fearless (Taylor’s version)", "Good Riddance (Deluxe)",
             "Концерт в МЭИ 17.02.90 (Manchester Files)", "Последний концерт в Таллине (13.04.1990)", "Война (ХОР)",
             "Апельсин. Электричество [Выргород]", "Богиня [ep]", "ЗАМАЙ LP", "No Love Deep Web", "(III)", "Abbey Road (2019 Mix)",
             "Ugly But Honest: 1996-1999", "Aftermath [UK Version]", "Camel", "Flora 1987", "Embryonic CD 1"):
    assert album_name(name, "Camel") == name, (name, album_name(name, "Camel"))
assert album_name("Embryonic CD 1", folder="CD 1") == "Embryonic"


def fixes(albums, library={}):
    """old -> new of the artist tags; albums: album -> the artists of its tracks, an album artist after |"""
    tracks = []
    for album, artists in albums.items():
        for x in artists:
            artist, _, albumartist = x.partition("|")
            tracks.append((album, album, {"title": ["x"], "album": [album], "artist": [artist], **({"albumartist": [albumartist]} if albumartist else {})}))
    return {x["old"]: x["new"] for x in wrong_tags(tracks, library)[0]}


assert fixes({"a": ["Beach Boys, The"]}, {"The Beach Boys": 1}) == {"Beach Boys, The": "The Beach Boys"}
assert fixes({"a": ["The Prodigy"] * 9, "b": ["Prodigy"]}) == {"Prodigy": "The Prodigy"}
assert fixes({"a": ["Red Hot Chili Peppers"] * 9, "b": ["Red Hot Chilli Peppers"]}) == {"Red Hot Chilli Peppers": "Red Hot Chili Peppers"}
assert fixes({"a": ["Cлава КПСС"]}, {"Слава КПСС": 1}) == {"Cлава КПСС": "Слава КПСС"}  # a Latin C
# without an album artist these would be an album of Various Artists
assert fixes({"a": ["Kanye West"] * 5 + ["Kanye West feat. Kid Cudi", "Kanye West feat. Mr Hudson"]}) == {"": "Kanye West"}
for albums, library in (
    ({"a": ["Убийцы"], "b": ["Убийцы CRYSTAL"], "c": ["RSAC & Убийцы Crystal"]}, {}),
    ({"a": ["Замай, Слава КПСС"], "b": ["Слава КПСС"]}, {"Слава КПСС & ЗАМАЙ": 2, "Замай": 5}),
    ({"a": ["Taylor Swift|Taylor Swift", "Taylor Swift feat. Ed Sheeran|Taylor Swift", "Taylor Swift, Fall Out Boy|Taylor Swift"]}, {}),
    ({"a": ["Minami Masato", "Les Rallizes Dénudés", "Miyako Ochi", "Acid Seven"]}, {}),
    ({"a": ["ЗАМАЙ"]}, {"Замай": 3}),  # the catalog evens out the capitals
    ({"a": ["P-Model"]}, {"核P-Model": 3}),
):
    assert not fixes(albums, library), fixes(albums, library)
assert wrong_tags([("rock/a", "a", {"title": ["x"], "artist": ["y"]})], {}) == ([], ["a: no album in 1 file"])
