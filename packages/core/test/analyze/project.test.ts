import { describe, expect, it } from "vitest";
import { loadSourceProject } from "../../src/analyze/project.js";
import { sourceDir } from "../helpers.js";

describe("source file discovery", () => {
  it("skips test and seed files but keeps real application code", () => {
    const project = loadSourceProject(sourceDir("exclusions"));
    const files = project.getSourceFiles().map((file) => file.getFilePath().split("/exclusions/")[1]);
    expect(files).toEqual(["real.ts"]);
  });
});
