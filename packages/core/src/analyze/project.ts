import { existsSync, readdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { Project, ts } from "ts-morph";

const SOURCE_EXTENSIONS = [".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"];
// `generated` is where ORM clients are emitted by convention; it is never application code.
// `__tests__`/`__mocks__` and `seed`/`seeds` are universal naming conventions (not specific to any
// one project) for test and database-seeding code, neither of which is a real request-handling
// code path — findings inside them are noise, not production bugs.
const SKIPPED_DIRECTORIES = new Set([
  "node_modules",
  "dist",
  "build",
  "out",
  "coverage",
  "generated",
  "__tests__",
  "__mocks__",
  "seed",
  "seeds",
]);
// `foo.test.ts`, `foo.spec.tsx`, ...: test files that live alongside the code they test rather
// than inside a `__tests__` directory.
const TEST_FILE_PATTERN = /\.(test|spec)\.[cm]?[jt]sx?$/;
// `seed.ts`, `prisma/seed.ts`, ...: Prisma's own documented seeding convention.
const SEED_FILE_PATTERN = /^seed\.[cm]?[jt]sx?$/;

function isSourceFile(name: string): boolean {
  return (
    !name.endsWith(".d.ts") &&
    SOURCE_EXTENSIONS.some((ext) => name.endsWith(ext)) &&
    !TEST_FILE_PATTERN.test(name) &&
    !SEED_FILE_PATTERN.test(name)
  );
}

function collectSourceFiles(dir: string, excluded: Set<string>, files: string[]): void {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name.startsWith(".") || SKIPPED_DIRECTORIES.has(entry.name) || excluded.has(path)) continue;
      collectSourceFiles(path, excluded, files);
    } else if (entry.isFile() && isSourceFile(entry.name)) {
      files.push(path);
    }
  }
}

/**
 * Loads every source file under `sourceDir` into a ts-morph project with a
 * working type checker. Uses the project's own tsconfig.json when present so
 * path aliases resolve.
 *
 * @param excludeDirs absolute directories to skip, e.g. generated Prisma client output
 */
export function loadSourceProject(sourceDir: string, excludeDirs: string[] = []): Project {
  const root = resolve(sourceDir);
  const tsConfigFilePath = join(root, "tsconfig.json");
  const project = existsSync(tsConfigFilePath)
    ? new Project({ tsConfigFilePath, skipAddingFilesFromTsConfig: true })
    : new Project({
        compilerOptions: {
          allowJs: true,
          jsx: ts.JsxEmit.Preserve,
          module: ts.ModuleKind.ESNext,
          moduleResolution: ts.ModuleResolutionKind.Bundler,
          target: ts.ScriptTarget.ES2022,
          strict: true,
          skipLibCheck: true,
          noEmit: true,
        },
      });

  const files: string[] = [];
  collectSourceFiles(root, new Set(excludeDirs.map((dir) => resolve(dir))), files);
  for (const file of files) project.addSourceFileAtPath(file);
  return project;
}
