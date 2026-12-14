"""Secure GitHub publication: one dedicated branch + one PR per mission, no direct push to the integration branch,
approvals bound to (mission, exact commit sha, Sandbox environment, target), tamper cases, Production/FISQORA refused.

Real: git repos (bare remote), worktrees, the production GitHubApi client over a real local HTTP socket.
Simulated: GitHub's own behaviour (tests/fake_github.py) and the Sandbox/CI probes. GitHub itself is NOT contacted."""
import secrets

import pytest

from conftest import make_cfg, run_git
from fake_github import FakeGitHub
from pmc_ai import git_ops, publish_guard, state
from pmc_ai.approvals import ApprovalKey
from pmc_ai.config import ConfigError, DEFAULTS, _merge, validate
from pmc_ai.github_api import GitHubApi
from pmc_ai.memory import Memory
from pmc_ai.pipeline import Orchestrator
from pmc_ai.router import ModelSpec, Router

FIX = [{"op": "replace", "path": "app/calc.py", "search": "return a - b", "replace": "return a + b"}]
PR_MODE = {"publish": {"deploy_mode": "pr_merge", "allow_direct_integration_push": False}}


@pytest.fixture
def gh(git_origin):
    g = FakeGitHub(git_origin["bare"])
    yield g
    g.close()


@pytest.fixture
def token(monkeypatch):
    t = "fake-" + secrets.token_hex(12)  # built at runtime: never a literal
    monkeypatch.setenv("PMC_GITHUB_TOKEN", t)
    return t


def build(tmp_path, git_origin, gh=None, ci="success", extra=None, sandbox=None, key=None):
    pub = {**PR_MODE["publish"], **({"github_api_base": gh.url} if gh else {})}
    cfg = make_cfg(tmp_path, git_origin["seed"], _merge({"publish": pub}, extra or {}))
    store = state.Store(tmp_path / "data" / "q.sqlite3")
    router = Router([ModelSpec.from_dict(m) for m in cfg["models"]], store)
    sb = sandbox if sandbox is not None else (lambda c, sha: {"healthy": True, "backend": {"git_sha": sha, "matches_expected": True}})
    orch = Orchestrator(cfg, store, router, {}, Memory(tmp_path / "data" / "mem.jsonl"), key or ApprovalKey(tmp_path / "data" / "k"),
                        ci_provider=lambda repo, sha: {"state": ci}, sandbox_checker=sb)
    return cfg, store, orch


def ready(store, orch):
    mid = store.submit(title="fix add", goal="make add() add", repo="proj", payload={"qa_profile": "unit", "edits": FIX})
    assert orch.drain() == [mid]
    assert store.get(mid)["status"] == state.READY_FOR_REVIEW
    return mid, orch.publish_preview(mid)


def approve_publish(orch, mid, pv):
    return orch.authorize(mid, "publish", pv["head_sha"], pv["publish_challenge"])


def remote_branches(git_origin):
    return set(run_git(git_origin["bare"], "for-each-ref", "--format=%(refname:short)", "refs/heads").split())


# ---- one dedicated branch + one PR per mission ----------------------------------------------------------------------
def test_publish_pushes_exact_commit_to_dedicated_branch_and_opens_exactly_one_pr(tmp_path, git_origin, gh, token):
    cfg, store, orch = build(tmp_path, git_origin, gh)
    integration_before = run_git(git_origin["bare"], "rev-parse", "integration/test").strip()
    mid, pv = ready(store, orch)
    assert pv["environment"] == "sandbox" and pv["branch"] == f"pmc-ai/{mid}"
    approve_publish(orch, mid, pv)
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.PUBLISHED, m["last_error"]
    assert run_git(git_origin["bare"], "rev-parse", pv["branch"]).strip() == pv["head_sha"]
    assert run_git(git_origin["bare"], "rev-parse", "integration/test").strip() == integration_before  # never pushed directly
    assert remote_branches(git_origin) == {"integration/test", pv["branch"]}
    prs = [r for r in gh.requests if r["method"] == "POST"]
    assert len(prs) == 1 and prs[0]["body"]["base"] == "integration/test" and prs[0]["body"]["head"] == pv["branch"]
    assert prs[0]["auth"] == f"Bearer {token}"
    pr = m["checkpoint"]["pull_request"]
    assert pr["state"] == "open" and pr["number"] == 1 and pr["url"].endswith("/pull/1")
    assert m["checkpoint"]["published_sha"] == pv["head_sha"]
    # idempotent: re-running PR creation (crash recovery) finds the existing PR instead of opening a second one
    again = orch._ensure_pr(store.get(mid), pv["head_sha"])
    assert again["number"] == 1 and len([r for r in gh.requests if r["method"] == "POST"]) == 1
    assert "sk-" not in str(prs[0]["body"]) and mid in prs[0]["body"]["body"]


def test_two_missions_get_two_branches_and_two_prs(tmp_path, git_origin, gh, token):
    cfg, store, orch = build(tmp_path, git_origin, gh)
    out = []
    for i in range(2):
        mid = store.submit(title=f"t{i}", goal="g", repo="proj", payload={"qa_profile": "unit", "commit_message": f"c{i}",
                                                                             "edits": FIX + [{"op": "create", "path": f"docs/n{i}.md", "content": f"{i}\n"}]})
        orch.drain()
        assert store.get(mid)["status"] == state.READY_FOR_REVIEW, store.get(mid)["last_error"]
        pv = orch.publish_preview(mid)
        approve_publish(orch, mid, pv)
        orch.drain()
        out.append(pv)
    assert out[0]["branch"] != out[1]["branch"]
    assert {r["body"]["head"] for r in gh.requests if r["method"] == "POST"} == {o["branch"] for o in out}


def test_publish_without_token_still_pushes_branch_but_reports_no_pr(tmp_path, git_origin, gh):
    cfg, store, orch = build(tmp_path, git_origin, gh)
    mid, pv = ready(store, orch)
    approve_publish(orch, mid, pv)
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.PUBLISHED and m["checkpoint"]["pull_request"]["state"] == "not_created"
    assert "PMC_GITHUB_TOKEN" in m["checkpoint"]["pull_request"]["reason"] and gh.requests == []


# ---- deploy goes through the PR, never a direct push -----------------------------------------------------------------
def published(tmp_path, git_origin, gh, **kw):
    cfg, store, orch = build(tmp_path, git_origin, gh, **kw)
    mid, pv = ready(store, orch)
    approve_publish(orch, mid, pv)
    orch.drain()
    assert store.get(mid)["status"] == state.PUBLISHED
    return cfg, store, orch, mid, pv


def test_deploy_merges_the_pr_bound_to_the_approved_sha_and_verifies_sandbox(tmp_path, git_origin, gh, token):
    seen = []
    cfg, store, orch, mid, pv = published(tmp_path, git_origin, gh, sandbox=lambda c, sha: seen.append(sha) or
                                           {"healthy": True, "backend": {"git_sha": sha, "matches_expected": True}})
    integration_before = run_git(git_origin["bare"], "rev-parse", "integration/test").strip()
    orch.authorize(mid, "deploy", pv["head_sha"], pv["deploy_challenge"])
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.DONE, m["last_error"]
    merges = [r for r in gh.requests if r["method"] == "PUT"]
    assert len(merges) == 1 and merges[0]["body"]["sha"] == pv["head_sha"] and merges[0]["body"]["merge_method"] == "squash"
    assert m["checkpoint"]["merged_sha"] == gh.prs[1]["merge_commit_sha"] and seen == [gh.prs[1]["merge_commit_sha"]]
    assert run_git(git_origin["bare"], "rev-parse", "integration/test").strip() == integration_before  # the tool itself never pushed there


def test_merge_blocked_by_protection_waits_then_fails_and_never_bypasses(tmp_path, git_origin, gh, token):
    cfg, store, orch, mid, pv = published(tmp_path, git_origin, gh, extra={"publish": {"max_merge_polls": 2}})
    gh.merge_mode = "blocked"
    orch.authorize(mid, "deploy", pv["head_sha"], pv["deploy_challenge"])
    orch.drain()
    assert store.get(mid)["status"] == state.DEPLOY_APPROVED and store.get(mid)["checkpoint"]["merge_polls"] == 1
    for _ in range(3):
        store.clock = (lambda t: (lambda: t))(store.clock() + 10**6)
        orch.drain()
    m = store.get(mid)
    assert m["status"] == state.FAILED and "not merged" in m["last_error"] and "approving review" in m["last_error"]
    assert run_git(git_origin["bare"], "rev-parse", "integration/test").strip() != pv["head_sha"]
    assert not any(r["method"] == "PUT" and r["body"].get("sha") != pv["head_sha"] for r in gh.requests)


def test_human_merge_is_detected_and_sandbox_verified(tmp_path, git_origin, gh, token):
    seen = []
    cfg, store, orch, mid, pv = published(tmp_path, git_origin, gh, sandbox=lambda c, sha: seen.append(sha) or
                                           {"healthy": True, "backend": {"git_sha": sha, "matches_expected": True}})
    human = gh.human_merge(1)
    orch.authorize(mid, "deploy", pv["head_sha"], pv["deploy_challenge"])
    orch.drain()
    assert store.get(mid)["status"] == state.DONE and seen == [human]
    assert not [r for r in gh.requests if r["method"] == "PUT"]


def test_pr_head_changed_after_approval_invalidates_deploy(tmp_path, git_origin, gh, token):
    cfg, store, orch, mid, pv = published(tmp_path, git_origin, gh)
    gh.head_override[1] = "f" * 40  # someone pushed another commit to the PR branch after the owner approved
    orch.authorize(mid, "deploy", pv["head_sha"], pv["deploy_challenge"])
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.FAILED and "approval invalidated" in m["last_error"]
    assert not [r for r in gh.requests if r["method"] == "PUT"]
    assert m["checkpoint"]["approval_deploy"] is None


def test_pr_retargeted_to_another_base_is_refused(tmp_path, git_origin, gh, token):
    cfg, store, orch, mid, pv = published(tmp_path, git_origin, gh)
    gh.base_override[1] = "main"
    orch.authorize(mid, "deploy", pv["head_sha"], pv["deploy_challenge"])
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.FAILED and "not the Sandbox integration branch" in m["last_error"]
    assert not [r for r in gh.requests if r["method"] == "PUT"]


def test_ci_red_blocks_merge_and_missing_token_blocks_deploy(tmp_path, git_origin, gh, token, monkeypatch):
    cfg, store, orch, mid, pv = published(tmp_path, git_origin, gh, ci="failure")
    orch.authorize(mid, "deploy", pv["head_sha"], pv["deploy_challenge"])
    orch.drain()
    assert store.get(mid)["status"] == state.FAILED and "CI gate" in store.get(mid)["last_error"]
    assert not [r for r in gh.requests if r["method"] == "PUT"]
    # no token at deploy time
    cfg, store, orch, mid, pv = published(tmp_path / "b", git_origin, gh)
    monkeypatch.delenv("PMC_GITHUB_TOKEN")
    orch.authorize(mid, "deploy", pv["head_sha"], pv["deploy_challenge"])
    orch.drain()
    assert store.get(mid)["status"] == state.FAILED and "PMC_GITHUB_TOKEN is not set" in store.get(mid)["last_error"]


def test_direct_integration_push_is_disabled_by_default_and_never_for_github(tmp_path, git_origin, gh):
    cfg, store, orch = build(tmp_path, git_origin, gh, extra={"publish": {"deploy_mode": "fast_forward"}})  # flag stays false
    mid, pv = ready(store, orch)
    approve_publish(orch, mid, pv)
    orch.drain()
    orch.authorize(mid, "deploy", pv["head_sha"], pv["deploy_challenge"])
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.FAILED and "direct push to the integration branch is disabled" in m["last_error"]
    assert run_git(git_origin["bare"], "rev-parse", "integration/test").strip() != pv["head_sha"]
    cfg["publish"]["allow_direct_integration_push"] = True
    for url in ("https://github.com/owner/proj.git", "git@github.com:owner/proj.git", "ssh://git@github.com/owner/proj.git"):
        with pytest.raises(publish_guard.PublishRefused, match="never allowed"):
            publish_guard.assert_direct_push_allowed(cfg, url)
    publish_guard.assert_direct_push_allowed(cfg, "/tmp/local/remote.git")  # a local bare remote has no branch protection to bypass


# ---- approvals bound to commit / mission / environment; tamper cases -----------------------------------------------
def test_approval_is_bound_to_mission_commit_action_environment_and_target(tmp_path):
    k = ApprovalKey(tmp_path / "k")
    sha, other = "a" * 40, "b" * 40
    c = k.challenge("m-000000000001", sha, "publish", "sandbox", "publish:owner/proj:pmc-ai/m-000000000001")
    assert k.verify("m-000000000001", sha, "publish", c, "sandbox", "publish:owner/proj:pmc-ai/m-000000000001")
    assert not k.verify("m-000000000002", sha, "publish", c, "sandbox", "publish:owner/proj:pmc-ai/m-000000000001")  # other mission
    assert not k.verify("m-000000000001", other, "publish", c, "sandbox", "publish:owner/proj:pmc-ai/m-000000000001")  # other commit
    assert not k.verify("m-000000000001", sha, "deploy", c, "sandbox", "publish:owner/proj:pmc-ai/m-000000000001")  # other action
    assert not k.verify("m-000000000001", sha, "publish", c, "sandbox", "publish:owner/other:pmc-ai/m-000000000001")  # other repo
    assert not k.verify("m-000000000001", sha, "publish", c[:-1] + ("0" if c[-1] != "0" else "1"), "sandbox", "publish:owner/proj:pmc-ai/m-000000000001")
    assert not k.verify("m-000000000001", sha, "publish", "", "sandbox", "x")
    for env in ("production", "prod", "fisqora", "staging", "Production "):
        with pytest.raises(publish_guard.PublishRefused):
            k.challenge("m-000000000001", sha, "publish", env, "")
        assert not k.verify("m-000000000001", sha, "publish", c, env, "")
    with pytest.raises(publish_guard.PublishRefused):
        k.challenge("m-000000000001", "short", "publish")  # only full commit ids
    k2 = ApprovalKey(tmp_path / "k2")  # another host/key cannot mint valid challenges
    assert not k2.verify("m-000000000001", sha, "publish", c, "sandbox", "publish:owner/proj:pmc-ai/m-000000000001")


@pytest.mark.parametrize("env", ["production", "prod", "fisqora", "staging", "PRODUCTION"])
def test_authorize_refuses_non_sandbox_environments(tmp_path, git_origin, env):
    cfg, store, orch = build(tmp_path, git_origin)
    mid, pv = ready(store, orch)
    with pytest.raises(publish_guard.PublishRefused, match="Sandbox only"):
        orch.authorize(mid, "publish", pv["head_sha"], pv["publish_challenge"], env)
    assert store.get(mid)["status"] == state.READY_FOR_REVIEW
    orch.authorize(mid, "publish", pv["head_sha"], pv["publish_challenge"], "SANDBOX")  # case-insensitive sandbox is fine


def test_authorize_rejects_other_missions_challenge_and_changed_sha(tmp_path, git_origin):
    cfg, store, orch = build(tmp_path, git_origin)
    mid, pv = ready(store, orch)
    mid2 = store.submit(title="t2", goal="g", repo="proj", payload={"qa_profile": "unit", "commit_message": "c2",
                                                                       "edits": FIX + [{"op": "create", "path": "docs/x.md", "content": "x\n"}]})
    orch.drain()
    pv2 = orch.publish_preview(mid2)
    with pytest.raises(PermissionError):
        orch.authorize(mid, "publish", pv["head_sha"], pv2["publish_challenge"])  # mission 2's approval used for mission 1
    with pytest.raises(PermissionError):
        orch.authorize(mid, "publish", pv2["head_sha"], pv2["publish_challenge"])  # mission 2's commit
    with pytest.raises(PermissionError):
        orch.authorize(mid, "publish", pv["head_sha"], pv["deploy_challenge"])  # deploy approval cannot publish


def tamper_commit(orch, store, mid, amend=False):
    wd = orch._workdir(store.get(mid))
    (wd / "app" / "calc.py").write_text("def add(a, b):\n    return a + b + 1\n", encoding="utf-8")
    if amend:
        run_git(wd, "commit", "-q", "-a", "--amend", "--no-edit")
    else:
        run_git(wd, "commit", "-q", "-a", "-m", "sneaky follow-up")


@pytest.mark.parametrize("amend", [False, True])
def test_commit_changed_after_approval_invalidates_it_and_nothing_is_pushed(tmp_path, git_origin, gh, token, amend):
    cfg, store, orch = build(tmp_path, git_origin, gh)
    mid, pv = ready(store, orch)
    approve_publish(orch, mid, pv)
    tamper_commit(orch, store, mid, amend)
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.FAILED and "approval invalidated" in m["last_error"]
    assert pv["branch"] not in remote_branches(git_origin) and not [r for r in gh.requests if r["method"] == "POST"]
    assert m["checkpoint"]["approval_publish"] is None and m["checkpoint"]["phase"] == ""
    # re-queuing cannot resurrect the stale approval: the mission has to be reviewed and approved again
    store.retry(mid)
    orch.drain()
    assert store.get(mid)["status"] != state.PUBLISHED and pv["branch"] not in remote_branches(git_origin)


def test_forged_checkpoint_or_approval_record_does_not_pass(tmp_path, git_origin, gh, token):
    cfg, store, orch = build(tmp_path, git_origin, gh)
    mid, pv = ready(store, orch)
    approve_publish(orch, mid, pv)
    tamper_commit(orch, store, mid)
    new_tip = git_ops.head_sha(orch._workdir(store.get(mid)), f"refs/heads/{pv['branch']}")
    rec = dict(store.get(mid)["checkpoint"]["approval_publish"])
    # attacker with DB write access rewrites edit_head and the approval record to the new commit but cannot mint the HMAC token
    store.set_stage(mid, "publish-approved", {"edit_head": new_tip, "approval_publish": {**rec, "head_sha": new_tip}})
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.FAILED and "does not verify" in m["last_error"]
    assert pv["branch"] not in remote_branches(git_origin)


def test_approval_expires(tmp_path, git_origin, gh, token):
    cfg, store, orch = build(tmp_path, git_origin, gh, extra={"publish": {"approval_ttl_s": 60}})
    mid, pv = ready(store, orch)
    approve_publish(orch, mid, pv)
    t0 = store.clock()
    store.clock = lambda: t0 + 3600
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.FAILED and "approval expired" in m["last_error"]
    assert pv["branch"] not in remote_branches(git_origin)


def test_approval_key_rotation_invalidates_pending_approvals(tmp_path, git_origin, gh, token):
    cfg, store, orch = build(tmp_path, git_origin, gh)
    mid, pv = ready(store, orch)
    approve_publish(orch, mid, pv)
    orch.approvals = ApprovalKey(tmp_path / "data" / "other-key")
    orch.drain()
    assert store.get(mid)["status"] == state.FAILED and "does not verify" in store.get(mid)["last_error"]
    assert pv["branch"] not in remote_branches(git_origin)


def test_stage_without_any_recorded_approval_is_refused(tmp_path, git_origin, gh, token):
    cfg, store, orch = build(tmp_path, git_origin, gh)
    mid, pv = ready(store, orch)
    store.set_stage(mid, "publish-approved", {"phase": "publish"})  # force the phase without going through authorize()
    store.transition(mid, state.PUBLISH_APPROVED)
    orch.drain()
    assert store.get(mid)["status"] == state.FAILED and "no publish approval recorded" in store.get(mid)["last_error"]
    assert pv["branch"] not in remote_branches(git_origin)


def test_push_branch_never_moves_protected_refs_and_pins_the_commit(tmp_path, git_origin):
    seed = git_origin["seed"]
    tip = git_ops.head_sha(seed)
    for br in ("main", "master", "integration/test", "release/1", "production", "prod-eu", "hotfix/x"):
        repo_cfg = {"integration_branch": "integration/test"}
        with pytest.raises(git_ops.GitError, match="protected"):
            git_ops.push_branch(seed, "origin", br, publish_guard.protected_patterns(repo_cfg), expected_sha=tip)
    run_git(seed, "branch", "pmc-ai/m-aaaaaaaaaaaa")
    with pytest.raises(git_ops.GitError, match="not the approved"):
        git_ops.push_branch(seed, "origin", "pmc-ai/m-aaaaaaaaaaaa", [], expected_sha="1" * 40)
    git_ops.push_branch(seed, "origin", "pmc-ai/m-aaaaaaaaaaaa", [], expected_sha=tip)
    assert run_git(git_origin["bare"], "rev-parse", "pmc-ai/m-aaaaaaaaaaaa").strip() == tip


def test_mission_may_only_publish_to_its_own_branch(tmp_path, git_origin):
    cfg = make_cfg(tmp_path, git_origin["seed"])
    repo = cfg["repos"]["proj"]
    publish_guard.check_mission_branch(cfg, repo, "m-0123456789ab", "pmc-ai/m-0123456789ab")
    for bad in ("pmc-ai/m-ffffffffffff", "integration/test", "main", "pmc-ai/m-0123456789ab/../x", "pmc-ai/"):
        with pytest.raises(publish_guard.PublishRefused):
            publish_guard.check_mission_branch(cfg, repo, "m-0123456789ab", bad)


# ---- Production / FISQORA are never targets -------------------------------------------------------------------------
def raw(extra_repo=None, publish=None):
    repo = {"path": "/x", "base_ref": "origin/integration/test", "integration_branch": "integration/test", "github_repo": "owner/proj", **(extra_repo or {})}
    return _merge(DEFAULTS, {"repos": {"proj": repo}, **({"publish": publish} if publish else {})})


@pytest.mark.parametrize("extra", [
    {"github_repo": "acme/fisqora-app"}, {"github_repo": "FISQORA/api"}, {"integration_branch": "main"}, {"integration_branch": "master"},
    {"integration_branch": "production"}, {"integration_branch": "release/2026"}, {"integration_branch": "prod-eu"}, {"integration_branch": "hotfix/1"},
    {"github_repo": "not a repo"}])
def test_config_refuses_production_or_fisqora_targets(extra):
    with pytest.raises(ConfigError):
        validate(raw(extra))


@pytest.mark.parametrize("publish", [
    {"environment": "production"}, {"environment": "fisqora"}, {"deploy_mode": "yolo"}, {"branch_prefix": "integration/"}, {"branch_prefix": "main/"},
    {"branch_prefix": ""}, {"branch_prefix": "pmc"}, {"github_api_base": "https://evil.example.com"}, {"github_api_base": "http://api.github.com"},
    {"approval_ttl_s": 1}, {"merge_method": "octopus"}])
def test_config_refuses_unsafe_publish_settings(publish):
    with pytest.raises(ConfigError):
        validate(raw(publish=publish))


def test_config_accepts_the_real_sandbox_target():
    cfg = validate(raw({"github_repo": "Paulcioban1997/Avenqo-Platform-", "integration_branch": "integration/avenqo-sandbox-latest-20261113"}))
    assert cfg["publish"]["deploy_mode"] == "pr_merge" and cfg["publish"]["allow_direct_integration_push"] is False


def test_github_token_is_never_sent_to_a_non_github_host(monkeypatch):
    monkeypatch.setenv("PMC_GITHUB_TOKEN", "fake-" + secrets.token_hex(8))
    for url in ("https://evil.example.com", "https://api.github.com.evil.example.com", "http://169.254.169.254", "https://localhost"):
        with pytest.raises(publish_guard.PublishRefused):
            GitHubApi(url)
    GitHubApi("https://api.github.com")
    api = GitHubApi("http://127.0.0.1:9")
    with pytest.raises(Exception):
        api.create_pr("owner/proj", title="t", body="b", head="pmc-ai/m-x", base="main")  # PRs may never target main


def test_remote_pointing_at_fisqora_or_production_is_refused_before_any_push(tmp_path, git_origin, gh, token):
    cfg, store, orch = build(tmp_path, git_origin, gh)
    mid, pv = ready(store, orch)
    approve_publish(orch, mid, pv)
    wd = orch._workdir(store.get(mid))
    run_git(wd, "remote", "set-url", "origin", "https://github.com/acme/fisqora-core.git")
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.FAILED and "forbidden" in m["last_error"]
    assert pv["branch"] not in remote_branches(git_origin) and gh.requests == []


def test_token_and_challenges_never_appear_in_events_or_checkpoint(tmp_path, git_origin, gh, token):
    cfg, store, orch, mid, pv = published(tmp_path, git_origin, gh)
    orch.authorize(mid, "deploy", pv["head_sha"], pv["deploy_challenge"])
    orch.drain()
    blob = str(store.events(mid, limit=1000))
    assert token not in blob and token not in str(store.get(mid))
    assert pv["publish_challenge"] not in blob and pv["deploy_challenge"] not in blob
