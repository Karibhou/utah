"""Hand-updated programs must be listed by Renovate, and only listed (#2602).

Each is pinned as a version plus a SHA-256 that Renovate cannot compute, so a
newer version belongs on the Dependency Dashboard instead of in an automatic PR.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# dependency: (file, pin prefix, datasource, upstream name of version "{}")
PINS = {
    "nvidia-driver": (
        "scripts/install-nvidia.sh",
        'driver_version="${UTAH_NVIDIA_DRIVER_VERSION:-',
        "custom.nvidia-driver",
        "{}/",
    ),
    "ublue-os/uupd": (
        "Containerfile",
        "ARG UUPD_VERSION=",
        "github-releases",
        "{}",
    ),
    "v4l2loopback/v4l2loopback": (
        "scripts/install-v4l2loopback.sh",
        'V4L2LOOPBACK_VERSION="${UTAH_V4L2LOOPBACK_VERSION:-',
        "github-tags",
        "v{}",
    ),
}


def _regex(pattern: str) -> str:
    return re.sub(r"\(\?<(\w+)>", r"(?P<\1>", pattern)


class RenovateHandPinsTests(unittest.TestCase):
    def setUp(self):
        self.renovate = json.loads((ROOT / "renovate.json").read_text())

    def _manager(self, dep: str) -> dict:
        managers = [m for m in self.renovate["customManagers"] if m.get("depNameTemplate") == dep]
        self.assertEqual(len(managers), 1, f"expected one Renovate manager for {dep}")
        return managers[0]

    def _resolved(self, dep: str, update_type: str) -> dict:
        """Merge the package rules that apply, later ones winning as in Renovate."""
        resolved: dict = {}
        for rule in self.renovate["packageRules"]:
            if (
                dep in rule.get("matchDepNames", [])
                and "custom.regex" in rule.get("matchManagers", ["custom.regex"])
                and update_type in rule.get("matchUpdateTypes", [update_type])
            ):
                resolved.update(rule)
        return resolved

    def test_each_pin_is_read_by_its_manager(self):
        for dep, (rel, prefix, datasource, upstream) in PINS.items():
            with self.subTest(dep=dep):
                manager = self._manager(dep)
                self.assertEqual(manager["datasourceTemplate"], datasource)
                self.assertTrue(
                    any(re.search(p.strip("/"), rel) for p in manager["managerFilePatterns"]),
                    f"managerFilePatterns skips {rel}",
                )
                text = (ROOT / rel).read_text()
                pinned = re.findall(rf'^{re.escape(prefix)}([^}}"\s]+)', text, re.M)
                self.assertEqual(len(pinned), 1, f"expected one {dep} pin in {rel}")
                found = [
                    m["currentValue"]
                    for s in manager["matchStrings"]
                    for m in re.finditer(_regex(s), text)
                ]
                self.assertEqual(found, pinned)
                # The upstream name has to reduce to the form the pin uses.
                extract = re.match(
                    _regex(manager.get("extractVersionTemplate", "^(?<version>.+)$")),
                    upstream.format(pinned[0]),
                )
                self.assertIsNotNone(extract)
                self.assertEqual(extract["version"], pinned[0])

    def test_updates_wait_for_approval_on_the_dashboard(self):
        for dep in PINS:
            for update_type in ("patch", "minor", "major"):
                with self.subTest(dep=dep, update_type=update_type):
                    rule = self._resolved(dep, update_type)
                    self.assertIs(rule.get("dependencyDashboardApproval"), True)
                    self.assertIs(rule.get("automerge"), False)

    def test_nvidia_driver_stays_in_its_branch(self):
        self.assertIs(self._resolved("nvidia-driver", "major").get("enabled"), False)
        for update_type in ("patch", "minor"):
            self.assertIsNot(self._resolved("nvidia-driver", update_type).get("enabled"), False)

        # The branch is the major number, and 595.99.02 sorts below 595.112.13.
        versioning = self._manager("nvidia-driver")["versioningTemplate"].removeprefix("regex:")
        older, newer = (
            {k: int(v or 0) for k, v in re.match(_regex(versioning), version).groupdict().items()}
            for version in ("595.99.02", "595.112.13")
        )
        self.assertEqual(older["major"], newer["major"])
        self.assertLess(older["minor"], newer["minor"])

    def test_nvidia_datasource_reads_nvidias_download_index(self):
        source = self.renovate["customDatasources"]["nvidia-driver"]
        self.assertEqual(source["format"], "html")
        self.assertEqual(
            source["defaultRegistryUrlTemplate"],
            "https://download.nvidia.com/XFree86/Linux-x86_64/",
        )


if __name__ == "__main__":
    unittest.main()
