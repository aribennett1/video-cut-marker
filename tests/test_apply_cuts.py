import json
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'apply_cuts.py'


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Requires FFmpeg')
class ApplyCutsTests(unittest.TestCase):
    def test_crossfade_with_audio_and_tiny_head(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source.mp4'
            subprocess.run([
                'ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                'color=c=blue:s=64x64:r=30:d=3', '-f', 'lavfi', '-i',
                'anullsrc=r=48000:cl=stereo', '-t', '3',
                '-c:v', 'libx264', '-c:a', 'aac', str(source)
            ], check=True)
            cuts = root / 'cuts.json'
            cuts.write_text(json.dumps({
                'schemaVersion': 1, 'operation': 'remove',
                'timeUnit': 'microseconds', 'source': {'durationUs': 3_000_000},
                'cuts': [
                    {'startUs': 103, 'endUs': 500_000},
                    {'startUs': 1_500_000, 'endUs': 1_750_000},
                ],
            }))
            output = root / 'output.mp4'
            result = subprocess.run([
                sys.executable, str(SCRIPT), str(cuts), str(source),
                '--software', '-o', str(output)
            ], input='y\n', text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            streams = json.loads(subprocess.check_output([
                'ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(output)
            ]))['streams']
            self.assertEqual({s['codec_type'] for s in streams}, {'video', 'audio'})
            subprocess.run([
                'ffmpeg', '-v', 'error', '-i', str(output), '-f', 'null', '-'
            ], check=True)
            # Make the missing stream deterministic across FFmpeg versions:
            # some versions retain an audio packet even for a 103 us interval.
            head = root / 'head.mp4'
            subprocess.run([
                'ffmpeg', '-v', 'error', '-i', str(source), '-an',
                '-frames:v', '1', '-c:v', 'libx264', str(head)
            ], check=True)
            spec = importlib.util.spec_from_file_location('apply_cuts', SCRIPT)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            joined = root / 'joined.mp4'
            module.crossfade_join(
                [head, source], True, ['-c:v', 'libx264'], '30/1', joined
            )
            subprocess.run([
                'ffmpeg', '-v', 'error', '-i', str(joined), '-f', 'null', '-'
            ], check=True)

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
