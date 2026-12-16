"""Comprehensive unit tests and live MCP stdio smoke tests for RT Lab plugin."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import numpy as np

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SERVER_DIR = PLUGIN_ROOT / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

import data_loader  # noqa: E402
import physics  # noqa: E402
import server  # noqa: E402

SITE_DATA = Path("/home/craigm26/projects/craigm26/personalsite-rtlab/public/rtlab/data")
RUNS_DIR = Path("/home/craigm26/projects/craigm26/rtlab-runs")


class TestNoScipyAndManifest(unittest.TestCase):
    def test_no_scipy_imported(self) -> None:
        self.assertNotIn("scipy", sys.modules)
        for mod_file in ("physics.py", "data_loader.py", "server.py"):
            src = (SERVER_DIR / mod_file).read_text(encoding="utf-8")
            self.assertNotIn("import scipy", src)
            self.assertNotIn("from scipy", src)

    def test_plugin_manifest_strict_fields(self) -> None:
        allowed = {
            "name",
            "displayName",
            "version",
            "description",
            "logo",
            "author",
            "homepage",
            "repository",
            "suggestedPrompts",
            "disabled",
        }
        manifest = json.loads((PLUGIN_ROOT / "plugin.json").read_text(encoding="utf-8"))
        self.assertTrue(set(manifest.keys()).issubset(allowed))
        self.assertEqual(manifest["name"], "rtlab")
        self.assertEqual(manifest["displayName"], "RT Lab · Matter for Humanity")
        self.assertEqual(manifest["version"], "0.2.0")
        self.assertEqual(manifest["homepage"], "https://matterforhumanity.org")
        self.assertEqual(manifest["logo"], "assets/logo.svg")
        self.assertEqual(len(manifest["suggestedPrompts"]), 3)
        logo_path = PLUGIN_ROOT / manifest["logo"]
        self.assertTrue(logo_path.is_file())
        svg = logo_path.read_text(encoding="utf-8")
        self.assertIn('viewBox="0 0 128 128"', svg)
        self.assertIn("<svg", svg)

    def test_mcp_config(self) -> None:
        cfg = json.loads((PLUGIN_ROOT / "mcp_config.json").read_text(encoding="utf-8"))
        self.assertIn("mcpServers", cfg)
        wb = cfg["mcpServers"]["workbench"]
        self.assertEqual(wb["command"], "python3")
        self.assertEqual(wb["args"], ["${PLUGIN_ROOT}/server/server.py"])
        self.assertEqual(wb["env"]["RTLAB_DATA_DIR"], "${PLUGIN_DATA}")


class TestEliashbergPhysics(unittest.TestCase):
    def test_mgb2_accuracy(self) -> None:
        dat_text, _ = server.LOADER.load_spectrum_dat("mgb2")
        w, a2f = physics.parse_a2f_text(dat_text, unit="meV")
        mom = physics.spectral_moments(w, a2f)
        tc_el = physics.eliashberg_tc(w, a2f, mu_star=0.10)
        tc_ad = physics.allen_dynes_tc(mom["lambda"], mom["omega_log_mev"], mom["omega_2_mev"], 0.10)
        # Benchmark mgb2-benchmark.json: lambda=0.899, wlog=55.887, AD=39.795 K, Eliashberg=44.179 K
        self.assertAlmostEqual(mom["lambda"], 0.899, delta=0.005)
        self.assertAlmostEqual(mom["omega_log_mev"], 55.89, delta=0.3)
        self.assertAlmostEqual(tc_ad, 39.80, delta=0.4)
        self.assertLess(abs(tc_el - 44.179) / 44.179, 0.01)

    def test_al_accuracy(self) -> None:
        dat_text, _ = server.LOADER.load_spectrum_dat("al")
        w, a2f = physics.parse_a2f_text(dat_text, unit="meV")
        tc_el = physics.eliashberg_tc(w, a2f, mu_star=0.10)
        # Benchmark al-benchmark.json: Eliashberg=1.025 K
        self.assertLess(abs(tc_el - 1.025) / 1.025, 0.05)
        self.assertGreater(tc_el, 0.9)
        self.assertLess(tc_el, 1.15)

    def test_two_mode_example(self) -> None:
        # RT Lab tc-map.json synthetic two-mode anchor: 40 meV (0.7) + 140 meV (1.6), lambda=2.3 -> 243.221 K
        modes = [{"omega_mev": 40.0, "coupling": 0.7}, {"omega_mev": 140.0, "coupling": 1.6}]
        mom = physics.mode_moments(modes)
        tc_el = physics.eliashberg_tc_modes(modes, mu_star=0.10)
        tc_ad = physics.allen_dynes_tc(mom["lambda"], mom["omega_log_mev"], mom["omega_2_mev"], 0.10)
        self.assertAlmostEqual(mom["lambda"], 2.3, places=6)
        self.assertAlmostEqual(mom["omega_log_mev"], 95.619, delta=0.1)
        self.assertAlmostEqual(tc_ad, 215.907, delta=0.3)
        self.assertLess(abs(tc_el - 243.221) / 243.221, 0.01)

    def test_einstein_strong_coupling_limit(self) -> None:
        # Allen-Dynes 1975 strong-coupling asymptote at mu*=0: Tc -> 0.1827 * sqrt(lambda) * omega_E / kB
        w_e = 100.0
        for lam_e, min_ratio in ((25.0, 0.975), (100.0, 0.990)):
            tc = physics.eliashberg_tc_modes(
                [{"omega_mev": w_e, "coupling": lam_e}],
                mu_star=0.0,
                lo=50.0,
                hi=50000.0,
            )
            asymp = 0.1827 * (lam_e ** 0.5) * w_e / physics.KB_MEV_PER_K
            ratio = tc / asymp
            self.assertGreater(ratio, min_ratio)
            self.assertLess(ratio, 1.01)

    def test_gap_to_293k_100mev(self) -> None:
        # claims.json need-100mev: single mode at 100 meV needs lambda >= 3.34 at mu*=0.10
        gap = physics.gap_to_293k(lam=1.0, omega_log_mev=100.0, omega_2_mev=100.0, mu_star=0.10)
        self.assertFalse(gap["reached"])
        self.assertIsNotNone(gap["lambda_needed"])
        self.assertAlmostEqual(gap["lambda_needed"], 3.34, delta=0.05)
        self.assertAlmostEqual(gap["lambda_factor"], gap["lambda_needed"], delta=0.02)
        self.assertGreater(gap["omega_factor"], 1.0)

    def test_withdrawn_srnh4b6c6_refused(self) -> None:
        res = server.rtlab_solve_eliashberg(spectrum_id="srnh4b6c6")
        sc = res.structuredContent
        self.assertFalse(res.isError)
        self.assertEqual(sc["status"], "withdrawn")
        self.assertTrue(sc["refused"])
        self.assertIsNone(sc["eliashberg_tc_k"])
        self.assertIsNone(sc["allen_dynes_tc_k"])
        self.assertEqual(sc["correction_id"], "2026-09-23-srnh4b6c6")
        self.assertIn("-41 kbar", sc["withdrawal_reason"])
        self.assertIn("-14.6 THz", sc["withdrawal_reason"])

        det = server.app_get_spectrum_detail("SrNH₄B₆C₆")
        self.assertEqual(det.structuredContent["status"], "withdrawn")
        self.assertTrue(det.structuredContent["refused"])

    def test_all_active_spectra_and_curve_cap(self) -> None:
        expected = {
            "al": (0.8, 1.3),
            "mgb2": (42.5, 45.5),
            "mg2irh6": (128.0, 134.0),
            "li2auh6": (94.0, 100.0),
            "limgauh6": (116.0, 122.0),
            "mg2rhh6": (30.0, 34.0),
            "ca2irh6": (0.0, 1.0),
        }
        for sid, (lo_k, hi_k) in expected.items():
            res = server.rtlab_solve_eliashberg(spectrum_id=sid, mu_star=0.10)
            sc = res.structuredContent
            self.assertEqual(sc["status"], "ok", msg=sid)
            self.assertGreaterEqual(sc["eliashberg_tc_k"], lo_k, msg=sid)
            self.assertLessEqual(sc["eliashberg_tc_k"], hi_k, msg=sid)
            self.assertEqual(len(sc["mu_sensitivity"]), 4)
            self.assertLessEqual(len(sc["curve"]), 180)
            self.assertGreater(len(sc["curve"]), 20)


class TestGatesAndLedger(unittest.TestCase):
    def test_six_gates_pass_and_individual_failures(self) -> None:
        passing = dict(
            dos_at_fermi_level=12.0,
            abs_final_stress_kbar=2.5,
            lowest_phonon_thz=-0.05,
            lambda_gap_relative=0.04,
            hydrogen_participation=0.72,
            lambda_val=1.9,
            omega_log_mev=110.0,
        )
        ok_res = server.rtlab_check_gates(**passing).structuredContent
        self.assertEqual(ok_res["overall_status"], "pass_all")
        self.assertEqual(ok_res["passed_count"], 6)
        self.assertIsNone(ok_res["first_failed_gate"])
        self.assertIn("not a superconductor", ok_res["passing_means"])
        self.assertEqual(len(ok_res["claim_requires"]), 3)

        cases = [
            ("metal", {"dos_at_fermi_level": 0.005}),
            ("relaxed", {"abs_final_stress_kbar": 41.0}),
            ("stable", {"lowest_phonon_thz": -1.2}),
            ("spectrum_valid", {"lambda_gap_relative": 0.35}),
            ("hydrogen_carries", {"hydrogen_participation": 0.30}),
            ("strong_coupling", {"lambda_val": 1.2, "omega_log_mev": 110.0}),
            ("strong_coupling", {"lambda_val": 1.8, "omega_log_mev": 65.0}),
        ]
        for expected_gate, override in cases:
            kwargs = {**passing, **override}
            sc = server.rtlab_check_gates(**kwargs).structuredContent
            self.assertEqual(sc["overall_status"], "fail", msg=expected_gate)
            self.assertEqual(sc["first_failed_gate"], expected_gate)

    def test_gates_from_record_path_and_private_refusal(self) -> None:
        sc = server.rtlab_check_gates(record_path="mg2irh6-a2f.json").structuredContent
        # Mg2IrH6 passes gates 0..4 (DOS 16.3, stress -1.4, fmin 0, gap ~0, pH 0.70) but fails gate 5 (wlog 63 < 80)
        self.assertEqual(sc["first_failed_gate"], "strong_coupling")
        self.assertEqual(sc["passed_count"], 5)

        priv = server.rtlab_check_gates(record_path="/home/craigm26/projects/craigm26/rtlab-private/x.json")
        self.assertTrue(priv.isError)
        self.assertIn("rtlab-private", priv.content[0].text)

    def test_ledger_history_warnings(self) -> None:
        w = server.rtlab_query_ledger(claim_id="srnh4b6c6-a2f-lambda").structuredContent
        self.assertEqual(len(w["claims"]), 1)
        c = w["claims"][0]
        self.assertEqual(c["status"], "withdrawn")
        self.assertEqual(c["correction"], "2026-09-23-srnh4b6c6")
        self.assertIn("WITHDRAWN", c["warning"])

        sup = server.rtlab_query_ledger(claim_id="mg2irh6-a2f-lambda-range").structuredContent
        self.assertEqual(len(sup["claims"]), 1)
        cs = sup["claims"][0]
        self.assertEqual(cs["status"], "superseded")
        self.assertEqual(cs["superseded_by"], "mg2irh6-q8-lambda-range")
        self.assertEqual(cs["correction"], "2026-12-10-mg2irh6-q8")
        self.assertIn("SUPERSEDED", cs["warning"])

        no_hist = server.rtlab_query_ledger(query="SrNH4B6C6", include_history=False).structuredContent
        self.assertTrue(all(x["status"] == "active" for x in no_hist["claims"]))


class TestAtlasAndBoardAndJudge(unittest.TestCase):
    def test_atlas_filters_and_density_grid(self) -> None:
        full = server.rtlab_query_atlas(limit=10).structuredContent
        self.assertEqual(full["total_spectra"], 27187)
        self.assertEqual(full["total_matched"], 27187)
        self.assertEqual(len(full["rows"]), 10)
        dg = full["density_grid"]
        self.assertEqual(dg["nx"], 48)
        self.assertEqual(dg["ny"], 25)
        self.assertEqual(len(dg["in_bar_dots"]), 30)
        self.assertGreater(len(dg["cells"]), 50)

        bar = server.rtlab_query_atlas(in_bar_only=True, limit=100).structuredContent
        self.assertEqual(bar["total_matched"], 30)
        self.assertEqual(len(bar["rows"]), 30)

        h_only = server.rtlab_query_atlas(has_h=True, limit=5).structuredContent
        self.assertEqual(h_only["total_matched"], 6109)

        el_filter = server.rtlab_query_atlas(elements=["B", "C"], exclude_elements=["H"], limit=200).structuredContent
        self.assertLessEqual(len(el_filter["rows"]), 100)
        for row in el_filter["rows"]:
            self.assertIn("B", row["elements"])
            self.assertIn("C", row["elements"])
            self.assertNotIn("H", row["elements"])

        hull_warn = server.rtlab_query_atlas(max_e_above_hull=0.05, limit=5).structuredContent
        self.assertTrue(any("rtlab_pbe_hull_check" in w for w in hull_warn["warnings"]))

    def test_runs_board_tolerances_and_credit_math(self) -> None:
        sc = server.rtlab_runs_board(pick_recommended=True, monthly_units=20.0, machine="T4", floor_units=3.0).structuredContent
        self.assertEqual(sc["summary"]["total_jobs"], 6)
        self.assertEqual(sc["tolerances"]["mgb2_grid_agree_within"], 0.002)
        self.assertEqual(sc["tolerances"]["crystal_agree_within"], 0.01)
        self.assertEqual(sc["tolerances"]["unstable_agree_within_cm1"], 5.0)
        # GPU refused -> switched to cpu-highmem; floor raised to 10
        self.assertEqual(sc["credit_estimate"]["machine"], "cpu-highmem")
        self.assertEqual(sc["credit_estimate"]["floor_units"], 10.0)
        self.assertGreater(sc["credit_estimate"]["typical_runs_per_month"], 0)
        self.assertIsNotNone(sc["recommended_job"])
        self.assertIn("auto-donor.ipynb", sc["auto_donor_colab_url"])
        self.assertEqual(sc["portal_url"], "https://matterforhumanity.org")
        self.assertEqual(sc["dropbox_url"], "https://submit.craigmerry.com")
        self.assertEqual(sc["submit_portal_url"], "https://submit.matterforhumanity.org")
        self.assertEqual([t["id"] for t in sc["tracks"]], [
            "superconductors", "batteries", "climate-catalysts", "clean-magnets", "clean-solar"
        ])
        self.assertGreaterEqual(len(sc["warnings"]), 2)

        # Filtering by a track accepting proposals returns 0 jobs and appends --track to CLI commands
        sc_bat = server.rtlab_runs_board(track="batteries", monthly_units=25.0).structuredContent
        self.assertEqual(sc_bat["selected_track"], "batteries")
        self.assertEqual(sc_bat["summary"]["total_jobs"], 0)
        self.assertIn("--track batteries", sc_bat["commands"]["setup_monthly"])
        self.assertIn("--track batteries", sc_bat["commands"]["batch_colab"])
        self.assertIn("track=batteries", sc_bat["donate_url"])

    def test_judge_bundle_real_unstable_and_forged(self) -> None:
        real_tgz = RUNS_DIR / "tests" / "real.tgz"
        unstable_tgz = RUNS_DIR / "tests" / "unstable.tgz"
        if not real_tgz.is_file() or not unstable_tgz.is_file():
            self.skipTest("rtlab-runs test fixtures not present locally")

        r1 = server.rtlab_judge_bundle(str(real_tgz)).structuredContent
        self.assertEqual(r1["verdict"], "unconfirmed")
        self.assertTrue(r1["submission_ready"])
        self.assertEqual(len(r1["lambda"]), 10)

        r2 = server.rtlab_judge_bundle(str(unstable_tgz)).structuredContent
        self.assertEqual(r2["verdict"], "unstable")
        self.assertTrue(r2["submission_ready"])
        self.assertIsNone(r2["lambda"])
        self.assertLess(r2["lowest_cm1"], -20.0)

        # Forged bundle: tamper with fit.in inside a copy of real.tgz
        with tempfile.TemporaryDirectory() as tmp:
            forged = Path(tmp) / "forged.tgz"
            with tarfile.open(real_tgz, "r:gz") as src, tarfile.open(forged, "w:gz") as dst:
                for m in src.getmembers():
                    raw = src.extractfile(m).read()
                    if m.name == "fit.in":
                        raw = raw + b"\n! tampered\n"
                    info = tarfile.TarInfo(name=m.name)
                    info.size = len(raw)
                    dst.addfile(info, io.BytesIO(raw))
            rf = server.rtlab_judge_bundle(str(forged)).structuredContent
            self.assertEqual(rf["verdict"], "rejected")
            self.assertFalse(rf["submission_ready"])
            self.assertIn("fit.in", rf["why"])

            # Extra unexpected entry forgery
            extra_forged = Path(tmp) / "extra.tgz"
            with tarfile.open(real_tgz, "r:gz") as src, tarfile.open(extra_forged, "w:gz") as dst:
                for m in src.getmembers():
                    raw = src.extractfile(m).read()
                    info = tarfile.TarInfo(name=m.name)
                    info.size = len(raw)
                    dst.addfile(info, io.BytesIO(raw))
                evil = b"#!/bin/sh\necho pwn\n"
                ei = tarfile.TarInfo(name="evil.sh")
                ei.size = len(evil)
                dst.addfile(ei, io.BytesIO(evil))
            re_res = server.rtlab_judge_bundle(str(extra_forged)).structuredContent
            self.assertEqual(re_res["verdict"], "rejected")
            self.assertIn("unexpected entry", re_res["why"])


class TestHullAndContributionsAndOffline(unittest.TestCase):
    def test_pbe_hull_check_online_mock_and_offline(self) -> None:
        fake_resp = {
            "data": {
                "attributes": {
                    "chemical_formula_reduced": "Li2BH6",
                    "_alexandria_hull_distance": 0.215,
                    "_alexandria_decomposition": "LiBH4 + LiH + H2",
                }
            }
        }
        with mock.patch.object(server, "_fetch_optimade_json", return_value=fake_resp):
            sc = server.rtlab_pbe_hull_check(["agm006188326"]).structuredContent
            self.assertTrue(sc["network_available"])
            row = sc["results"][0]
            self.assertEqual(row["status"], "ok")
            self.assertEqual(row["formula"], "Li2BH6")
            self.assertAlmostEqual(row["hull_distance_mev_atom"], 215.0, places=1)
            self.assertIn("false stability trap", row["interpretation"])

        with mock.patch.object(server, "_fetch_optimade_json", side_effect=urllib.error.URLError("offline")):
            sc_off = server.rtlab_pbe_hull_check(["agm006188326"]).structuredContent
            self.assertFalse(sc_off["network_available"])
            self.assertEqual(sc_off["results"][0]["status"], "offline_error")

    def test_prepare_contribution_drafts_and_refusals(self) -> None:
        # Colab donation draft (with track and bulk batch options)
        c_colab = server.rtlab_prepare_contribution(
            kind="donate_colab",
            monthly_units=30,
            floor_units=15,
            machine="cpu-highmem",
            track="superconductors",
            max_runs=4,
            budget_units=0.75,
            board_name="Ada",
        ).structuredContent
        self.assertEqual(c_colab["status"], "draft_ready")
        self.assertFalse(c_colab["submitted"])
        self.assertTrue(c_colab["requires_operator_review"])
        self.assertEqual(c_colab["portal_url"], "https://matterforhumanity.org")
        self.assertEqual(c_colab["dropbox_url"], "https://submit.craigmerry.com")
        self.assertTrue(any("--monthly-units 30" in cmd and "--track superconductors" in cmd for cmd in c_colab["commands"]))
        self.assertTrue(any("--max-runs 4" in cmd and "--budget-units 0.75" in cmd for cmd in c_colab["commands"]))

        # Partner Lab HPC donation draft
        c_hpc = server.rtlab_prepare_contribution(
            kind="donate_hpc", track="batteries", board_name="StateU-HPC"
        ).structuredContent
        self.assertEqual(c_hpc["status"], "draft_ready")
        self.assertFalse(c_hpc["submitted"])
        self.assertEqual(c_hpc["partners_url"], "https://matterforhumanity.org/partners/")
        self.assertTrue(any("batch_runner.py" in cmd and "--track batteries" in cmd for cmd in c_hpc["commands"]))
        self.assertIn("Two-Independent-Institutions", c_hpc["confirmation_rule"])

        # Local donation draft
        c_loc = server.rtlab_prepare_contribution(kind="donate_local", job="mgb2-grid-16").structuredContent
        self.assertEqual(c_loc["kind"], "donate_local")
        self.assertFalse(c_loc["submitted"])
        self.assertTrue(any("docker run" in cmd for cmd in c_loc["commands"]))

        # Critique pre-check catches already-corrected SrNH4B6C6
        c_crit = server.rtlab_prepare_contribution(
            kind="critique",
            target="srnh4b6c6-a2f-lambda",
            problem="SrNH4B6C6 cell was not relaxed and has -41 kbar stress.",
        ).structuredContent
        self.assertEqual(c_crit["status"], "draft_ready")
        self.assertFalse(c_crit["submitted"])
        self.assertTrue(any(m["id"] == "2026-09-23-srnh4b6c6" for m in c_crit["already_corrected_matches"]))
        self.assertIn("template=critique.yml", c_crit["issue_url"])

        # Propose job: published material succeeds (including non-superconductor track)
        c_prop = server.rtlab_prepare_contribution(
            kind="propose_job",
            track="batteries",
            material="Na3V2(PO4)3 (R-3c) at 1 bar",
            doi_or_id="10.1021/cm5019184",
            question="Does Na3V2(PO4)3 converge in SCF energy and band gap on a 6x6x6 k-mesh?",
            pass_fail_rule="Total energy agrees within 1 mRy/atom and band gap within 0.05 eV.",
        ).structuredContent
        self.assertEqual(c_prop["status"], "draft_ready")
        self.assertEqual(c_prop["track"], "batteries")
        self.assertFalse(c_prop["submitted"])
        self.assertIn("template=propose-job.yml", c_prop["issue_url"])
        self.assertIn("track=batteries", c_prop["issue_url"])

        # Propose job: refuses unpublished / missing DOI / private markers
        c_ref1 = server.rtlab_prepare_contribution(
            kind="propose_job",
            material="NovelHydrideX",
            doi_or_id="",
            question="Does it superconduct?",
            pass_fail_rule="lambda >= 1.5",
        ).structuredContent
        self.assertEqual(c_ref1["status"], "refused_unpublished")

        c_ref2 = server.rtlab_prepare_contribution(
            kind="propose_job",
            material="Unpublished private candidate from rtlab-private",
            doi_or_id="10.1000/fake",
            question="Check stability",
            pass_fail_rule="fmin >= -0.5 THz",
        ).structuredContent
        self.assertEqual(c_ref2["status"], "refused_unpublished")

    def test_offline_fallback_and_privacy_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            offline = data_loader.RTDataLoader(
                data_dir=Path(tmp) / "cache",
                site_data_dir=Path(tmp) / "missing_site",
                runs_dir=Path(tmp) / "missing_runs",
                allow_network=False,
            )
            gates, src = offline.load_gates()
            self.assertEqual(src, "bundled_fallback")
            self.assertEqual(len(gates["gates"]), 6)
            board, bsrc = offline.load_board()
            self.assertEqual(bsrc, "bundled_fallback")
            self.assertEqual(len(board["jobs"]), 6)

        with self.assertRaises(PermissionError):
            data_loader.assert_public_path("/home/craigm26/projects/craigm26/rtlab-private/candidates.json")


class TestLiveMcpStdioProtocol(unittest.TestCase):
    def test_stdio_end_to_end_metadata_and_size_limits(self) -> None:
        proc = subprocess.Popen(
            [sys.executable, str(SERVER_DIR / "server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ},
        )
        try:
            def rpc(method: str, params: dict | None = None, rid: int = 1) -> dict:
                msg: dict = {"jsonrpc": "2.0", "id": rid, "method": method}
                if params is not None:
                    msg["params"] = params
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(json.dumps(msg) + "\n")
                proc.stdin.flush()
                line = proc.stdout.readline()
                self.assertTrue(line, f"Empty stdout from server on {method}")
                return json.loads(line)

            def notify(method: str) -> None:
                assert proc.stdin is not None
                proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
                proc.stdin.flush()

            init = rpc(
                "initialize",
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "rtlab-unittest", "version": "0.1.0"},
                },
                rid=1,
            )
            self.assertIn("resources", init["result"]["capabilities"])
            self.assertIn("tools", init["result"]["capabilities"])
            notify("notifications/initialized")

            tools_by_name = {t["name"]: t for t in rpc("tools/list", {}, rid=2)["result"]["tools"]}
            expected_tools = {
                "open_rtlab_workbench",
                "rtlab_solve_eliashberg",
                "rtlab_query_atlas",
                "rtlab_check_gates",
                "rtlab_query_ledger",
                "rtlab_runs_board",
                "rtlab_judge_bundle",
                "rtlab_pbe_hull_check",
                "rtlab_prepare_contribution",
                "app_get_spectrum_detail",
                "app_atlas_slice",
            }
            self.assertEqual(set(tools_by_name.keys()), expected_tools)

            wb_meta = tools_by_name["open_rtlab_workbench"]["_meta"]
            self.assertEqual(wb_meta["ui"]["resourceUri"], "ui://rtlab/workbench.html")
            ep_types = {e["type"] for e in wb_meta["com.google.antigravity/ui"]["entrypoints"]}
            self.assertEqual(ep_types, {"aux_pane", "global"})

            for app_tool in ("app_get_spectrum_detail", "app_atlas_slice"):
                self.assertEqual(tools_by_name[app_tool]["_meta"]["ui"]["visibility"], ["app"])

            resources = rpc("resources/list", {}, rid=3)["result"]["resources"]
            self.assertEqual(len(resources), 1)
            self.assertEqual(resources[0]["uri"], "ui://rtlab/workbench.html")
            self.assertEqual(resources[0]["mimeType"], "text/html;profile=mcp-app")
            self.assertFalse(resources[0]["_meta"]["ui"]["prefersBorder"])

            read_res = rpc("resources/read", {"uri": "ui://rtlab/workbench.html"}, rid=4)["result"]["contents"][0]
            self.assertEqual(read_res["mimeType"], "text/html;profile=mcp-app")
            self.assertGreater(len(read_res["text"]), 100)
            self.assertLess(len(read_res["text"].encode("utf-8")), 10 * 1024 * 1024)

            calls = [
                ("open_rtlab_workbench", {}),
                ("rtlab_solve_eliashberg", {"spectrum_id": "mgb2"}),
                ("rtlab_solve_eliashberg", {"spectrum_id": "srnh4b6c6"}),
                ("rtlab_query_atlas", {"in_bar_only": True}),
                ("rtlab_check_gates", {"dos_at_fermi_level": 5.0, "abs_final_stress_kbar": 1.0}),
                ("rtlab_query_ledger", {"query": "Mg2IrH6"}),
                ("rtlab_runs_board", {}),
                ("rtlab_prepare_contribution", {"kind": "donate_colab", "monthly_units": 20}),
                ("app_get_spectrum_detail", {"spectrum_id": "mg2irh6"}),
                ("app_atlas_slice", {"has_h": True, "limit": 20}),
            ]
            for idx, (tool_name, args) in enumerate(calls, start=10):
                resp = rpc("tools/call", {"name": tool_name, "arguments": args}, rid=idx)
                raw_bytes = len(json.dumps(resp).encode("utf-8"))
                self.assertLess(raw_bytes, 1_048_576, f"{tool_name} exceeded 1 MiB trajectory cap!")
                result = resp["result"]
                self.assertFalse(result.get("isError"), f"{tool_name} returned isError=True")
                self.assertTrue(result.get("content"))
                self.assertIsInstance(result.get("structuredContent"), dict)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()


if __name__ == "__main__":
    unittest.main()
