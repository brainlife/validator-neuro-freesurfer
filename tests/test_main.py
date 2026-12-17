"""Exercise the launcher against its published image, without MRI conversion.

RUN_DOCKER_TESTS=1 python -m unittest discover -s tests -v
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest


ROOT = Path(__file__).resolve().parents[1]
IMAGE = "brainlife/validator-neuro-freesurfer:1.0"
CONVERT_IMAGE = "brainlife/freesurfer-mini:6.0.1"
MISSING_PATH = "/__validator_missing_pythonpath__"
IMPORT = "from freesurfer_stats import CorticalParcellationStats; print('import OK')"


@unittest.skipUnless(os.environ.get("RUN_DOCKER_TESTS") == "1", "Set RUN_DOCKER_TESTS=1 to use Docker")
class LauncherTests(unittest.TestCase):
    def test_real_dependency_import_with_overridden_pythonpath(self):
        command = [
            "docker",
            "run",
            "--rm",
            "--platform",
            "linux/amd64",
            "--network",
            "none",
            "-e",
            "PYTHONPATH=" + MISSING_PATH,
            IMAGE,
        ]
        broken = subprocess.run(command + ["python3", "-c", IMPORT], capture_output=True, text=True, timeout=120)
        self.assertNotEqual(broken.returncode, 0)
        self.assertIn("ModuleNotFoundError: No module named 'freesurfer_stats'", broken.stderr)

        repaired = subprocess.run(
            command + ["env", "PYTHONPATH=/freesurfer-stats", "python3", "-c", IMPORT],
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(repaired.returncode, 0, repaired.stdout + repaired.stderr)
        self.assertIn("import OK", repaired.stdout)

    def test_convert_finds_freesurfer_with_overridden_environment(self):
        # No MRI volumes and no license here: mri_convert may fail on its input, which is fine.
        # What matters is that the shell finds it when PATH and FREESURFER_HOME are overridden.
        with tempfile.TemporaryDirectory(prefix="freesurfer-convert-test-") as temporary:
            work = Path(temporary).resolve()
            shutil.copy2(ROOT / "convert.sh", work / "convert.sh")
            (work / "config.json").write_text(json.dumps({"output": "subject"}))
            (work / "secondary").mkdir()
            result = subprocess.run(
                [
                    "docker", "run", "--rm", "--platform", "linux/amd64", "--network", "none",
                    "--user", str(os.getuid()) + ":" + str(os.getgid()),
                    "-v", str(work) + ":" + str(work), "-w", str(work),
                    "-e", "PATH=/usr/local/bin:/usr/bin:/bin",
                    "-e", "FREESURFER_HOME=/__validator_missing_freesurfer__",
                    CONVERT_IMAGE, "./convert.sh",
                ],
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertNotIn("command not found", result.stderr)
            self.assertNotEqual(result.returncode, 127, result.stderr)

    def test_main_reads_utf8_config_with_overridden_pythonpath(self):
        with tempfile.TemporaryDirectory(prefix="freesurfer-validator-test-") as temporary:
            work = Path(temporary).resolve()
            for name in ("main", "validate.py"):
                shutil.copy2(ROOT / name, work / name)
            stats = work / "subject" / "stats"
            stats.mkdir(parents=True)
            (stats / "wmparc.stats").write_text(
                "# Measure BrainSeg, BrainSegVol, Brain Segmentation Volume, 123.0, mm^3\n"
            )
            config = {"output": "subject", "_outputs": [{"archive": {"desc": "検査"}}]}
            (work / "config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
            runtime = work / "bin"
            runtime.mkdir()
            shim = runtime / "singularity"
            shim.write_text(
                "#!"
                + sys.executable
                + "\n"
                + textwrap.dedent("""\
                import os
                from pathlib import Path
                import subprocess
                import sys

                arguments = sys.argv[1:]
                image_index = next(index for index, value in enumerate(arguments) if value.startswith("docker://"))
                image = arguments[image_index].removeprefix("docker://")
                command = arguments[image_index + 1:]
                if image == "brainlife/freesurfer-mini:6.0.1" and command == ["./convert.sh"]:
                    # This test has no MRI volumes. Conversion is a separate stage.
                    Path("conversion.skipped").touch()
                    sys.exit(0)
                if image != "brainlife/validator-neuro-freesurfer:1.0":
                    raise RuntimeError("Unexpected container: " + image)
                work = os.getcwd()
                result = subprocess.run([
                    "docker", "run", "--rm", "--platform", "linux/amd64", "--network", "none",
                    "--user", str(os.getuid()) + ":" + str(os.getgid()),
                    "-v", work + ":" + work, "-w", work,
                    # Reproduce the ASCII default used on the cluster.
                    "-e", "LC_ALL=C", "-e", "PYTHONUTF8=0", "-e", "PYTHONCOERCECLOCALE=0",
                    "-e", "PYTHONPATH=/__validator_missing_pythonpath__", image,
                ] + command, timeout=120)
                sys.exit(result.returncode)
            """)
            )
            shim.chmod(0o755)
            environment = dict(os.environ, FREESURFER_LICENSE="test-only license")
            environment["PATH"] = str(runtime) + os.pathsep + os.environ.get("PATH", "")

            result = subprocess.run(
                ["bash", "./main"],
                cwd=work,
                env=environment,
                capture_output=True,
                text=True,
                timeout=180,
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            product = json.loads((work / "product.json").read_text())
            self.assertEqual(product["errors"], [])
            self.assertEqual(product["warnings"], [])
            self.assertEqual(product["brainlife"][0]["data"][0]["x"], [123.0])
            measures = json.loads((work / "secondary" / "wmparc.json").read_text())
            self.assertEqual(measures["BrainSegVol"]["value"], 123.0)
            self.assertTrue((work / "output" / "output").is_symlink())
            self.assertEqual((work / "output" / "output").resolve(), work / "subject")
            self.assertTrue((work / "conversion.skipped").exists())


if __name__ == "__main__":
    unittest.main()
