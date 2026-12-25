#!/usr/bin/env python3
# Run with python3 apply_cuts.py
import argparse
import json
import shutil
import shlex
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path


def seconds(us):
    return f'{us / 1_000_000:.6f}'


def kept_ranges(data, duration):
    if data.get('schemaVersion') != 1 or data.get('operation') != 'remove' or data.get('timeUnit') != 'microseconds':
        raise ValueError('Expected schemaVersion 1, remove operation, microseconds')
    cursor = 0
    keep = []
    for cut in sorted(data['cuts'], key=lambda c: c['startUs']):
        start, end = cut['startUs'], cut['endUs']
        if not isinstance(start, int) or not isinstance(end, int) or not 0 <= start < end <= duration:
            raise ValueError(f'Invalid cut: {cut}')
        if start > cursor:
            keep.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < duration:
        keep.append((cursor, duration))
    return keep


def prompt_path(label):
    while True:
        raw = input(f'{label} (drag file here and press Enter): ').strip()
        if not raw:
            continue
        candidates = [Path(raw).expanduser()]
        try:
            parts = shlex.split(raw)
            if len(parts) == 1:
                candidates.append(Path(parts[0]).expanduser())
        except ValueError:
            pass
        for path in candidates:
            if path.is_file():
                return path
        print('File not found. Please try again.')


def prompt_crossfade():
    while True:
        answer = input('CrossFade (y/n): ').strip().lower()
        if answer in ('y', 'n'):
            return answer == 'y'
        print('Please enter y or n.')


def crossfade_join(paths, audio, encoder, fps, final):
    # Use actual encoded video durations to align transitions to frames.
    durations = []
    has_audio = []
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-filter_complex_threads', '1']
    for path in paths:
        path = str(path)
        cmd += ['-i', path]
        streams = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', path]))['streams']
        info = next(s for s in streams if s['codec_type'] == 'video')
        durations.append(float(info['duration']))
        has_audio.append(any(s['codec_type'] == 'audio' for s in streams))
    filters = []
    for i, duration in enumerate(durations):
        filters.append(f'[{i}:v:0]fps={fps},format=yuv420p,setsar=1,settb=AVTB,setpts=PTS-STARTPTS[v{i}]')
        if audio:
            # Very short intervals can encode a video frame but no audio packets.
            source = f'[{i}:a:0]aresample=48000,apad' if has_audio[i] else 'anullsrc=r=48000:cl=stereo'
            filters.append(f'{source},atrim=duration={duration:.6f},asetpts=PTS-STARTPTS[a{i}]')
    v, a = 'v0', 'a0'
    elapsed = durations[0]
    for i in range(1, len(paths)):
        fade = min(0.5, durations[i-1]/2, durations[i]/2)
        if fade < 1 / float(Fraction(fps)):
            filters.append(f'[{v}][v{i}]concat=n=2:v=1:a=0[vx{i}]')
            v = f'vx{i}'
            if audio:
                filters.append(f'[{a}][a{i}]concat=n=2:v=0:a=1[ax{i}]')
                a = f'ax{i}'
            elapsed += durations[i]
            continue
        offset = elapsed - fade
        filters.append(f'[{v}][v{i}]xfade=transition=fade:duration={fade:.6f}:offset={offset:.6f}[vx{i}]')
        v = f'vx{i}'
        if audio:
            filters.append(f'[{a}][a{i}]acrossfade=d={fade:.6f}:c1=tri:c2=tri[ax{i}]')
            a = f'ax{i}'
        elapsed += durations[i] - fade
    cmd += ['-filter_complex', ';'.join(filters), '-map', f'[{v}]']
    if audio:
        cmd += ['-map', f'[{a}]', '-c:a', 'aac', '-b:a', '192k']
    subprocess.run(cmd + encoder + ['-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(final)], check=True)


def main():
    p = argparse.ArgumentParser(description='Remove JSON cut ranges from a video.')
    p.add_argument('json', type=Path, nargs='?')
    p.add_argument('video', type=Path, nargs='?')
    p.add_argument('-o', '--output', type=Path)
    p.add_argument('--software', action='store_true', help='Use libx264 instead of Apple hardware encoding')
    p.add_argument('--bitrate', default='12M', help='Apple encoder video bitrate (default: 12M)')
    p.add_argument('--dry-run', action='store_true')
    args = p.parse_args()
    args.json = args.json or prompt_path("JSON cuts file")
    args.video = args.video or prompt_path("Source video")
    crossfade = prompt_crossfade()
    data = json.loads(args.json.read_text())
    duration = data['source']['durationUs']
    keep = kept_ranges(data, duration)
    if not keep:
        raise ValueError('Cuts remove the entire video')
    output = args.output or args.video.with_name(args.video.stem + '_edited.mp4')
    if output.resolve() == args.video.resolve() or output.exists():
        raise ValueError(f'Output already exists or is the source: {output}')
    if output.suffix.lower() != '.mp4':
        raise ValueError('Output must have an .mp4 extension')
    if not args.video.is_file():
        raise ValueError(f'Video not found: {args.video}')
    if data['source'].get('fileSizeBytes') not in (None, args.video.stat().st_size):
        raise ValueError('Video size differs from JSON source; check that you selected the original video')
    total = sum(b-a for a,b in keep)
    print(f'Original: {float(seconds(duration))/60:.2f} min | Removed: {float(seconds(duration-total))/60:.2f} min | Final: {float(seconds(total))/60:.2f} min', flush=True)
    if crossfade and len(keep) > 1:
        overlap = sum(min(500_000, (b-a)/2, (d-c)/2) for (a,b),(c,d) in zip(keep, keep[1:]))
        print(f'Crossfade enabled: estimated final duration {(total-overlap)/60_000_000:.2f} min', flush=True)
    print(f'{len(data["cuts"])} cuts, {len(keep)} retained segments. Output: {output}', flush=True)
    if args.dry_run:
        return
    for tool in ('ffmpeg', 'ffprobe'):
        if not shutil.which(tool):
            raise ValueError(f'{tool} not found. Install FFmpeg first.')
    probe = json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(args.video)]))
    audio = any(s['codec_type']=='audio' for s in probe['streams'])
    actual = float(probe['format']['duration'])
    if abs(actual-duration/1e6)>0.25:
        raise ValueError(f'Video duration ({actual}s) differs from JSON source ({seconds(duration)}s)')
    encoder = ['-c:v','libx264','-preset','fast','-crf','18'] if args.software else ['-c:v','h264_videotoolbox','-b:v',args.bitrate]
    # Encode retained intervals independently with accurate input seeking, then join without re-encoding video.
    with tempfile.TemporaryDirectory(prefix='video-cuts-', dir=output.resolve().parent) as tmp:
        tmp = Path(tmp)
        paths = []
        for i,(start,end) in enumerate(keep):
            print(f'Segment {i+1}/{len(keep)}: {seconds(start)} - {seconds(end)}', flush=True)
            cmd = ['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-ss',seconds(start),'-i',str(args.video),'-t',seconds(end-start),'-map','0:v:0']
            if audio:
                cmd += ['-map','0:a:0']
            cmd += encoder + ['-pix_fmt','yuv420p']
            if audio:
                cmd += ['-c:a','aac','-b:a','192k']
            path = tmp / f'{i:04d}.mp4'
            subprocess.run(cmd+[str(path)],check=True)
            streams = json.loads(subprocess.check_output([
                'ffprobe', '-v', 'error', '-select_streams', 'v:0',
                '-show_streams', '-of', 'json', str(path)
            ]))['streams']
            if not streams:
                print(f'Skipping segment {i+1}: no video frames were encoded in this interval.', flush=True)
                continue
            paths.append(path)
        if not paths:
            raise ValueError('Retained intervals contain no encodable video frames')
        manifest = tmp/'segments.txt'
        manifest.write_text(''.join(f"file '{path.name}'\n" for path in paths))
        final = tmp/'final.mp4'
        if crossfade and len(paths) > 1:
            video_stream = next(s for s in probe['streams'] if s['codec_type'] == 'video')
            fps = video_stream.get('avg_frame_rate', '0/0')
            if fps in ('0/0', '0/1'):
                fps = video_stream['r_frame_rate']
            crossfade_join(paths, audio, encoder, fps, final)
        else:
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-f','concat','-safe','0','-i',str(manifest),'-c','copy','-movflags','+faststart',str(final)],check=True)
        if output.exists():
            raise ValueError(f'Output already exists: {output}')
        final.rename(output)
    print(f'Done: {output}')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f'Error: {exc}')
