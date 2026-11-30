// Local node_repl adapter: one gamectl command returns metadata and a viewed JPEG.
import {execFile} from "node:child_process";
import {readFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import {resolve} from "node:path";

export function createGameClient({session, venv = ".venv", root = fileURLToPath(new URL("../../", import.meta.url)),
                                  adb, runtimeDir, screenshotShortEdge}) {
  if (!session) throw new Error("需要显式指定 session");
  root = resolve(root);
  venv = resolve(root, venv);
  const entry = fileURLToPath(new URL("gamectl.py", import.meta.url));
  const args = ["--root", root, "--session", session];
  if (adb) args.push("--adb", adb);
  if (runtimeDir) args.push("--runtime-dir", runtimeDir); // Fixtures only; never bypass a real device lock.
  if (screenshotShortEdge) args.push("--screenshot-short-edge", String(screenshotShortEdge));
  return {
    async step(request, output) {
      const result = await new Promise((resolve, reject) => {
        // Pass all arguments separately; user JSON is never interpreted as shell code.
        execFile("sh", ["-c", '. "$1/bin/activate" || exit\nshift\nexec python3 "$@"',
          "gamectl", venv, entry, ...args, "step", "--input-json", JSON.stringify(request)],
        {maxBuffer: 1024 * 1024}, (error, stdout) => {
          if (!stdout.trim()) return reject(error || new Error("gamectl 未返回 JSON"));
          try { resolve(JSON.parse(stdout)); } catch (parseError) { reject(parseError); }
        });
      });
      output.write(result);
      if (result.screenshot_path) {
        await output.emitImage({bytes: await readFile(resolve(root, result.screenshot_path)), mimeType: "image/jpeg"});
      }
      return result;
    },
  };
}
