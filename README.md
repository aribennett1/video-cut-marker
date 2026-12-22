# Video Cut Marker

Mark sections to remove from a video, preview your edits, and export a cut list. Your video stays on your device.

## Run locally

You need Python 3. From the project directory, start the local server:

```sh
cd /Users/ericbennett/video-cut-marker
python3 -m http.server 5173 --bind 127.0.0.1
```

Open [http://localhost:5173](http://localhost:5173) in your browser, then click **Open video** to choose a local video file. Keep the terminal running while using the app. Press **Ctrl+C** in the terminal to stop the server.

If you have Node.js and npm installed, you can also start it with:

```sh
npm start
```

No dependency installation or build step is required. The npm command also requires Python 3.

## Use the app

- Use **Start Cut** and **End Cut** (or **C**) to mark sections to remove.
- Choose **Original** or **Preview Edited** to watch with or without the marked sections.
- Click the **▶** beside a cut to play from one second before it using the selected playback mode.
- Export the cut list to save or share your editing instructions.

## Run tests

With Node.js installed, install development tools (which also enables the pre-commit hook):

```sh
npm install
```

The hook formats staged files with Prettier. To format all supported files or check formatting:

```sh
npm run format
npm run format:check
```

Run the tests:

```sh
npm test
```
