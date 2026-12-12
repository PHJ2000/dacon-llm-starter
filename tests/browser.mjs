import { journey } from "./journey.mjs";
import { execFileSync, spawn } from "node:child_process";
import { once } from "node:events";
import { createInterface } from "node:readline";
import { mkdtemp, rm, readFile } from "node:fs/promises";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { pathToFileURL } from "node:url";
const py =
  process.env.CLIPROOM_TEST_PYTHON ||
  (process.platform === "win32"
    ? ".venv/Scripts/python.exe"
    : ".venv/bin/python");
const root = await mkdtemp(join(tmpdir(), "cliproom-browser-"));
const folder = join(root, "example");
const child = spawn(py, ["tests/serve.py"], {
  stdio: ["ignore", "pipe", "inherit"],
});
const closed = once(child, "exit");
try {
  const stream = createInterface({ input: child.stdout });
  const port = await Promise.race([
    once(stream, "line").then((a) => Number(a[0])),
    closed.then(() => NaN),
  ]);
  if (!Number.isInteger(port) || port < 1)
    throw Error("임시 서버를 열지 못했습니다.");
  execFileSync(py, ["src/run.py", "--output-dir", folder]);
  const result = await readFile(join(folder, "result.json"), "utf8");
  for (const url of [
    "http://127.0.0.1:" + port,
    pathToFileURL(join(folder, "report.html")).href,
  ]) {
    for (const width of [1376, 390]) await journey(url, width, result);
  }
} finally {
  if (child.exitCode === null) child.kill();
  await closed;
  await rm(root, { recursive: true });
}
