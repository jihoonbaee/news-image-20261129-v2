import { readFile, mkdir, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { createHash } from "node:crypto";

const stored = await readFile(new URL("entry.png.b64", import.meta.url), "ascii");
if (!/^[A-Za-z0-9+/]+={0,2}\n$/.test(stored)) {
  throw new Error("The image payload must be a single canonical base64 line.");
}
const imageBytes = Buffer.from(stored.trimEnd(), "base64");
if (imageBytes.toString("base64") + "\n" !== stored) {
  throw new Error("The image payload did not round-trip canonically.");
}
if (imageBytes.length > 1024 * 1024 || imageBytes.length < 33) {
  throw new Error("The image violates the entry size limit.");
}
if (imageBytes.subarray(0, 8).toString("hex") !== "89504e470d0a1a0a" ||
    imageBytes.readUInt32BE(16) !== 1024 || imageBytes.readUInt32BE(20) !== 1024) {
  throw new Error("Expected the complete 1024 by 1024 PNG payload.");
}
const outputFolder = resolve(process.env.MAKEFUN_OUTPUT_DIR || "/output");
await mkdir(outputFolder, { recursive: true });
const destination = join(outputFolder, "entry.png");
await writeFile(destination, imageBytes);
console.log(JSON.stringify({ output: destination, bytes: imageBytes.length,
  sha256: createHash("sha256").update(imageBytes).digest("hex") }));
