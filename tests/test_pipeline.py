

def test_stage_salt_changes_only_that_stage_and_those_after():
    """STAGE_SALT: a fix in one stage (the translation to Matchete) redoes that stage and the ones that read it, not
    SARAH."""
    from hepmate import pipeline as pl
    def hashes():
        h = {}
        for st in pl.STAGES:
            h[st.name] = pl.stage_hash(st, "model", {}, h)
        return h
    before = hashes()
    old = pl.STAGE_SALT.get("matchete")
    pl.STAGE_SALT["matchete"] = "x"
    try:
        after = hashes()
    finally:                                   # put back the salt it had (it has one since 12 Dec 2026)
        if old is None:
            pl.STAGE_SALT.pop("matchete")
        else:
            pl.STAGE_SALT["matchete"] = old
    changed = {n for n in before if before[n] != after[n]}
    assert "matchete" in changed and "dsixtools" in changed and "sarah" not in changed and "spheno" not in changed
