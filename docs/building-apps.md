# Building apps

![An app right after its first step: what was done on the left, the app itself on the right, ready to try](pictures/app.png)

This one was planned with two taps and built in 12 minutes by the local model: you type the value of a chip register and see what
its bits mean.

**Build an app** on Home. Say what it should do and pick what kind it is:

| Kind | What you get |
|---|---|
| Web app | A page that opens by double-click and works offline. You try it right in the project |
| Command line | A Python program, or one file made with Go that just runs, for Windows and ARM too |
| For my server | A small web server (Python or Go) with a `compose.yaml`: unpack it on the server, then `docker compose up -d` |
| Linux desktop | A program with its own window, as a `.deb` |
| Android | An `.apk`. Off by default: it needs Google's Android tools, and you have to accept Google's license for them yourself (`ANDROID_SDK` in the `Dockerfile`). Building one has never been tried |

- **Start from my code**: add one zip or the files, then say what should change. In a project, **Put your version in** (Files)
  takes the code back after you changed it yourself.
- **Rebuild one I have**: it studies a program you own and writes your own version of it. It writes the new one in a second
  step that only sees the description, not the original.
- Every finished change is kept as a **version**. *What changed* shows the lines, and you can go back to any version.
- It tests what it makes: `app_test` runs the tests, `browser_test` opens a page (at phone size too), clicks and types,
  `app_gui` does the same with a window. The pictures of the last test show on the app's page. With a virtual machine
  switched on it can also install and try the finished app there.
- Libraries come from PyPI, npm and the Go module server through `deps_fetch`, by exact name. The sandbox itself stays
  offline.
- The preview of a web app inside RE Bench is sealed off, so what the app saves is forgotten when you reload it there. In the
  downloaded app it stays.

Checks: `bench/test_creator.py`.
