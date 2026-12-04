from unittest.mock import patch

import pytest

import scjn.release as release
from nota2md import cache, snapshot_links


@pytest.fixture(autouse=True)
def _cache_dir_global_aislado(tmp_path):
    """`nota2md.cache.CACHE_DIR`/`scjn.cache.CACHE_DIR` are the defaults every
    release read falls back to when a caller passes no `cache_dir` of their
    own (issues #117/#209). Left pointing at their real, OS-wide defaults, a
    test that forgets to override them would silently read whatever this
    machine happens to have downloaded or installed there (the release assets,
    the link files of `nota2md.snapshot_links`) instead of the fixture it set
    up, and pass or fail depending on host state alone -- same reasoning as
    `dofjson`'s own `tests/conftest.py`.

    With `nota2md.cache.CACHE_DIR` on an empty directory, `legal_provisions`
    finds no link file and answers every "auto" call from the DOF, silently:
    that is the state the DOF-path tests of `test_builder.py` want. A test
    that wants the SCJN path patches the lookup again on top (or writes a link
    file), and the patch reverts afterwards.

    Also clears the two in-process memos (`scjn.release`'s index and
    `nota2md.snapshot_links`'s link files), which would otherwise leak one
    test's fabricated data into the next.
    """
    release._MEMO_INDICE_GLOBAL.clear()
    snapshot_links.clear_links_memo()
    with patch.object(cache, "CACHE_DIR", tmp_path / "cache-inexistente"), \
            patch("scjn.cache.CACHE_DIR", tmp_path / "cache-scjn-inexistente"):
        yield
    release._MEMO_INDICE_GLOBAL.clear()
    snapshot_links.clear_links_memo()
