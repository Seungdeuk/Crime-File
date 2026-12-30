def test_opening_guidance_is_personal_except_public_alibi(ctx, mkgame):
    rv = ctx.catalog.by_id("ep00-lost-trophy").variants[5]
    for c in rv.characters:
        c.role.firstLine = f"intro-{c.id}"
        c.role.actionGuide = f"private-action-{c.id}"
        c.role.culpritTip = f"private-tip-{c.id}"  # 방어적으로 무고한 역할의 값도 차단
        c.role.publicAlibi = f"public-alibi-{c.id}"
    g = mkgame(start=False)
    assert all("publicAlibi" not in row for row in g.state(g.host)["players"])
    g.start()
    for p in g.players:
        state = g.state(p)
        assert "private-" not in str(state)
        for row in state["players"]:
            assert row["publicAlibi"] == f"public-alibi-{row['characterId']}"
        me = g.char(p)
        response = g.client.get(f"/api/rooms/{g.code}/me/role", headers=p.h)
        assert response.status_code == 200
        card = response.json()
        assert card["firstLine"] == f"intro-{me}"
        assert card["actionGuide"] == f"private-action-{me}"
        assert card["publicAlibi"] == f"public-alibi-{me}"
        if me == g.culprit_id:
            assert card["culpritTip"] == f"private-tip-{me}"
        else:
            assert "culpritTip" not in card
