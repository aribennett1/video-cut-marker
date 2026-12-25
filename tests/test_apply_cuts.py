import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'apply_cuts.py'


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Requires FFmpeg')
class ApplyCutsTests(unittest.TestCase):
    def test_crossfade_with_empty_short_and_normal_tail(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source.mp4'
            subprocess.run([
                'ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                'color=c=blue:s=64x64:r=30:d=2', '-c:v', 'libx264', str(source)
            ], check=True)
            for name, duration, end in [
                ('empty', 2_033_333, 2_000_000),
                ('short', 2_000_000, 1_966_666),
                ('normal', 2_000_000, 1_500_000),
            ]:
                with self.subTest(name=name):
                    cuts = root / f'{name}.json'
                    cuts.write_text(json.dumps({
                        'schemaVersion': 1, 'operation': 'remove',
                        'timeUnit': 'microseconds', 'source': {'durationUs': duration},
                        'cuts': [{'startUs': 1_000_000, 'endUs': end}],
                    }))
                    output = root / f'{name}.mp4'
                    result = subprocess.run([
                        sys.executable, str(SCRIPT), str(cuts), str(source),
                        '--software', '-o', str(output)
                    ], input='y\n', text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    if name == 'empty':
                        self.assertIn('no video frames', result.stdout)
                    subprocess.run([
                        'ffmpeg', '-v', 'error', '-i', str(output), '-f', 'null', '-'
                    ], check=True)


if __name__ == '__main__':
    unittest.main()
