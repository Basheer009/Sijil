"""The HTTP API, in-process through Starlette's TestClient, on a fresh notebook."""

from __future__ import annotations

import base64
import io
from pathlib import Path

from fakeclaude import answer, write_session
from sijil import db as sijil_db


def test_bootstrap_on_a_new_notebook(client, sandbox):
    boot = client.get("/api/bootstrap").json()
    assert boot["version"] == boot["releases"][0]["version"]
    # A brand-new notebook has nothing new to announce, and starts on this version.
    assert boot["news"] == []
    assert boot["settings"]["last_seen_version"] == boot["version"]
    assert boot["projects"] == []
    assert boot["stats"]["notes"] == 0
    assert boot["claude_mem"] is False          # CLAUDE_MEM_DATA_DIR is empty
    assert (sandbox.data / "sijil.db").is_file()
    assert (sandbox.data / "sijil-steps.db").is_file()

    overview = client.get("/api/overview", params={"project_id": 0}).json()
    assert overview["project"] is None and overview["workspaces"] == []
    assert client.get("/api/overview", params={"project_id": 999}).status_code == 404


def make_project(client, sandbox, name: str) -> int:
    """A project the way a user gets one: Claude Code worked in a folder, and
    the sync filed it. Nothing else makes a project (3.18)."""
    folder = sandbox.work / name
    folder.mkdir(exist_ok=True)
    write_session(sandbox.claude, folder, [(f"What is {name} for?", answer(name))])
    client.post("/api/sessions/sync", json={})
    return next(p["id"] for p in client.get("/api/projects").json() if p["slug"] == name)


def test_projects_come_from_claude_with_distinct_colours(client, sandbox):
    # Sijil makes no project of its own: the route is gone.
    assert client.post("/api/projects", json={"name": "tidepool"}).status_code in (404, 405)
    made = [make_project(client, sandbox, n) for n in ("tidepool", "lantern", "orchard")]
    projects = {p["id"]: p for p in client.get("/api/projects").json()}
    assert [projects[i]["slug"] for i in made] == ["tidepool", "lantern", "orchard"]
    assert len({projects[i]["color"] for i in made}) == 3
    renamed = client.patch(f"/api/projects/{made[1]}", json={"name": "Lantern"}).json()
    assert renamed["name"] == "Lantern"
    names = {p["name"] for p in client.get("/api/projects").json()}
    assert names == {"tidepool", "Lantern", "orchard"}


def test_a_second_project_of_the_same_name_gets_its_own_slug(sandbox):
    database = sijil_db.Database()
    assert database.create_project("tidepool")["slug"] == "tidepool"
    assert database.create_project("tidepool")["slug"] == "tidepool-2"


def test_notes_folders_and_search(client, sandbox):
    pid = make_project(client, sandbox, "orchard")
    # A new note with no folder lands in the place's Scratch folder.
    note = client.post("/api/notes", json={"project_id": pid, "body": "Prune the pear trees in March",
                                           "format": "text"}).json()
    folders = client.get("/api/folders", params={"project_id": pid}).json()
    scratch = next(f for f in folders if f["name"] == "Scratch")
    assert note["folder_id"] == scratch["id"] and note["plain"] == 1

    md = client.post("/api/notes", json={"project_id": pid, "title": "Grafting",
                                         "body": "# Grafting\n\nUse `whip and tongue` cuts.",
                                         "format": "markdown"}).json()
    assert md["plain"] == 0

    edited = client.patch(f"/api/notes/{note['id']}",
                          json={"body": "Prune the pear trees in late February"}).json()
    assert "February" in edited["body"]
    assert client.get(f"/api/notes/{note['id']}").json()["body"].endswith("late February")

    # A folder of its own, the note moved into it; deleting the folder sends
    # its notes back to Scratch - never away.
    seasons = client.post("/api/folders", json={"project_id": pid, "name": "Seasons"}).json()
    client.patch(f"/api/notes/{note['id']}", json={"folder_id": seasons["id"]})
    assert client.get(f"/api/notes/{note['id']}").json()["folder_id"] == seasons["id"]
    assert client.delete(f"/api/folders/{seasons['id']}").status_code == 200
    assert client.get(f"/api/notes/{note['id']}").json()["folder_id"] == scratch["id"]
    # Scratch itself cannot go while notes are in it.
    refused = client.delete(f"/api/folders/{scratch['id']}")
    assert refused.status_code == 400 and "Scratch" in refused.json()["detail"]

    # Search: the place's notes box, and Search Everywhere.
    hits = client.get("/api/notes", params={"project_id": pid, "q": "pear"}).json()["items"]
    assert [n["id"] for n in hits] == [note["id"]]
    assert client.get("/api/notes", params={"project_id": pid, "q": "pear -february"}).json()["items"] == []
    groups = {g["kind"]: g for g in client.get("/api/search", params={"q": "grafting"}).json()["groups"]}
    assert [i["id"] for i in groups["note"]["items"]] == [md["id"]]
    assert client.get("/api/search", params={"q": "g"}).json()["groups"] == []   # too short

    # Merge: the second note joins the first and is archived, not deleted.
    merged = client.post("/api/notes/merge", json={"ids": [note["id"], md["id"]]}).json()
    assert "whip and tongue" in merged["item"]["body"]
    assert client.get(f"/api/notes/{md['id']}").json()["archived"] == 1


def test_todos_link_and_finishing_archives_their_notes(client, sandbox):
    pid = make_project(client, sandbox, "tidepool")
    note = client.post("/api/capture", json={"to": "note", "text": "Tide tables for the week",
                                             "project_id": pid}).json()["item"]
    other = client.post("/api/notes", json={"project_id": pid, "body": "Buoy colours"}).json()
    assert client.post("/api/todos", json={"text": "  ", "project_id": pid}).status_code == 400
    todo = client.post("/api/todos", json={"text": "Check the tide tables\nbefore Friday",
                                           "project_id": pid,
                                           "links": [{"kind": "note", "id": note["id"]}]}).json()
    linked = client.post(f"/api/todos/{todo['id']}/links", json={"kind": "note", "id": other["id"]}).json()
    assert {(link["kind"], link["id"]) for link in linked["links"]} >= {("note", note["id"]), ("note", other["id"])}
    assert client.post(f"/api/todos/{todo['id']}/links", json={"kind": "spaceship", "id": 1}).status_code == 400

    listed = client.get("/api/todos", params={"project_id": pid}).json()
    assert [t["id"] for t in listed["items"]] == [todo["id"]] and listed["counts"]["open"] == 1

    # Done archives the linked notes; reopening brings back exactly those.
    client.patch(f"/api/todos/{todo['id']}", json={"done": 1})
    assert client.get(f"/api/notes/{note['id']}").json()["archived"] == 1
    assert client.get(f"/api/notes/{other['id']}").json()["archived"] == 1
    assert client.get("/api/todos", params={"project_id": pid}).json()["counts"]["open"] == 0
    client.patch(f"/api/todos/{todo['id']}", json={"done": 0})
    assert client.get(f"/api/notes/{note['id']}").json()["archived"] == 0
    assert client.get(f"/api/notes/{other['id']}").json()["archived"] == 0


def test_settings_are_coerced_to_their_defaults_type(client):
    out = client.patch("/api/settings", json={
        "sync_sessions_on_launch": "0",    # bool from a string
        "keep_running": "on",
        "read_width": "900",               # int from a string
        "backups_keep": "lots",            # unreadable -> the default
        "hidden_tabs": "media",            # not a list -> the default
        "place_overrides": [1, 2],         # not a dict -> the default
        "made_up_setting": 5,              # unknown keys are not stored
    }).json()
    assert out["sync_sessions_on_launch"] is False and out["keep_running"] is True
    assert out["read_width"] == 900 and out["backups_keep"] == 10
    assert out["hidden_tabs"] == ["commands", "media", "pad", "cmem"]
    assert out["place_overrides"] == {}
    assert "made_up_setting" not in out
    assert client.get("/api/settings").json()["read_width"] == 900


def test_sync_files_sessions_and_export_counts_them(client, sandbox):
    folder = sandbox.work / "tidepool"
    folder.mkdir()
    write_session(sandbox.claude, folder, [
        ("How do we read the tide gauge?", answer("the tide gauge")),
        ("And when does the harbour flood?", answer("harbour flooding")),
    ], title="Tide gauge")
    write_session(sandbox.claude, folder, [("What colour is the north buoy?", answer("buoy colours"))])

    first = client.post("/api/sessions/sync", json={}).json()
    assert first["created"] == 3
    project = next(p for p in client.get("/api/projects").json() if p["name"] == "tidepool")
    assert project["response_count"] == 3
    # Sync only adds: a second run files nothing new.
    assert client.post("/api/sessions/sync", json={}).json()["created"] == 0

    page = client.get("/api/responses", params={"project_id": project["id"], "q": "harbour"}).json()
    assert page["total"] == 1 and page["items"][0]["prompt"] == "And when does the harbour flood?"
    # A response is what Claude wrote: no route changes its text.
    rid = page["items"][0]["id"]
    assert client.patch(f"/api/responses/{rid}", json={"body": "edited"}).status_code == 400

    overview = client.get("/api/overview", params={"project_id": project["id"]}).json()
    assert [w["cwd"] for w in overview["workspaces"]] == [str(folder)]

    client.post("/api/notes", json={"project_id": project["id"], "body": "Gauge is on pier 3"})
    client.post("/api/todos", json={"project_id": project["id"], "text": "Calibrate the gauge"})
    plan = client.get("/api/export/plan", params={"project_id": project["id"]}).json()
    assert plan["history"] == 3 and plan["sessions"] == 2
    assert plan["notes"] == 1 and plan["todos"] == 1

    # No window: the export lands in the data folder's exports\.
    done = client.post("/api/export", json={"project_id": project["id"]}).json()
    target = Path(done["path"])
    assert target.parent == sandbox.data / "exports"
    assert done["written"]["history"] == 3 and done["written"]["notes"] == 1
    assert len(list((target / "sessions").glob("*.md"))) == 2
    assert "Calibrate the gauge" in (target / "todos.md").read_text(encoding="utf-8")


def test_update_check_is_asked_for_and_tells_only_of_a_newer_one(client, monkeypatch):
    from sijil import changelog, updates
    assert client.get("/api/settings").json()["update_check"] == "ask"
    assert client.get("/api/bootstrap").json()["update"] == {}
    found = {"version": "999.0.0", "title": "Far ahead", "url": updates.PAGE, "file": {}}
    monkeypatch.setattr(updates, "latest", lambda: found)
    told = client.post("/api/update/check").json()["found"]
    assert (told["version"], told["title"], told["winget"]) == ("999.0.0", "Far ahead", False)
    # From its source there is nothing to put in place of an exe: no button, and why.
    assert "git pull" in told["cannot"]
    assert client.post("/api/update/install").status_code == 409
    assert client.get("/api/bootstrap").json()["update"]["version"] == "999.0.0"
    monkeypatch.setattr(updates, "latest", lambda: {**found, "version": changelog.current()})
    assert client.post("/api/update/check").json()["found"] == {}

    def gone():
        raise updates.UpdateProblem("No network.")
    monkeypatch.setattr(updates, "latest", gone)
    answer = client.post("/api/update/check")
    assert (answer.status_code, answer.json()["detail"]) == (502, "No network.")


def test_versions_compare_as_numbers():
    from sijil import updates
    assert updates.newer("v3.17.0", "3.9.9") and not updates.newer("3.17", "3.17.0")
    assert not updates.newer("nightly", "3.17.0") and not updates.newer("", "3.17.0")


def test_a_picture_shown_to_claude_is_filed_with_its_turn(client, sandbox):
    from PIL import Image

    png = io.BytesIO()
    Image.new("RGB", (40, 30), (120, 90, 60)).save(png, "PNG")
    cwd = sandbox.work / "lantern"
    cwd.mkdir()
    write_session(sandbox.claude, cwd, [([
        {"type": "text", "text": "why is this screen so dark?"},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                     "data": base64.b64encode(png.getvalue()).decode()}},
    ], answer("the light"))])
    done = client.post("/api/sessions/sync", json={}).json()
    assert done["created"] == 1 and done["images"] == 1
    pid = client.get("/api/projects").json()[0]["id"]
    items = client.get("/api/media", params={"project_id": pid}).json()["items"]
    assert [(m["origin"], m["caption"]) for m in items] == [("claude", "")]
    turn = client.get(f"/api/media/{items[0]['id']}").json()["responses"]
    assert [r["prompt"] for r in turn] == ["why is this screen so dark?"]
