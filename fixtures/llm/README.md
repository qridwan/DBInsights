# Approach D fixtures (M9.3)

Cross-ORM fixtures for `services/analyzers/llm` — the opposite half of `fixtures/source/rules/`,
which is Prisma-only (consumed by `packages/core`'s rules). These are consumed by
`services/analyzers/llm/callsites.py` (`find_call_sites`) and, eventually, the accuracy
comparison in M9.5.

One directory per client: `drizzle/`, `typeorm/`, `raw-pg/` (node-postgres), `supabase/`
(`@supabase/supabase-js`), plus `raw-sql/` for bare `.sql` files with no ORM at all. Within each,
one subdirectory per rule category, each with `positive.ts` (should be flagged worth asking
about) and `near-miss.ts` (should not be, for *that* category — see below).

## Why near-miss assertions are per-category, not "zero windows"

A near-miss file can legitimately still produce a window for a *different* category than the one
it is a near-miss for. For example, TypeORM's `sequential-awaits/near-miss.ts` wraps two reads in
`Promise.all` (correctly producing no sequential-awaits pairing) but those reads still have no
`take`/`skip` bound, so they are separately — and correctly — flagged as missing-pagination
candidates. Tests assert the specific category signal is absent, not that the file produces no
windows at all.

## `missing-index` has no near-miss at the discovery layer

Discovery does not decide the missing-index category itself: it has no way to know which columns
are indexed. What it does is attach a schema excerpt (grepped by identifier) to any
missing-pagination candidate, so the Discoverer agent has the schema in front of it when it
judges whether a filtered column is missing an index. Each `missing-index/` directory therefore
has one `positive.ts` (filters on `status`, which `schema.sql` does not index) and a `schema.sql`
to attach — there is nothing to discover-and-reject here, only something to hand to the model.

## Known heuristic limits (left as-is, not bugs)

- Bare `.find()`, `.get()`, `.all()`, `.from()` are excluded from the call-verb list: they collide
  too often with `Array.prototype`/`Map`/`Object` methods of the same name. TypeORM's `.find()`
  is real-world coverage this therefore misses; `.findBy()`/`.findOneBy()` are covered instead.
- `.save()`/`.remove()` (TypeORM) are never treated as unbounded mutations: they act on specific
  entities passed in, not a criteria filter, so "no WHERE nearby" does not mean "unbounded" there.
- A raw `.query()`/`.execute()`/`.raw()` call is classified as a read or a mutation by the SQL
  keyword embedded in its string argument (`SELECT` vs. `UPDATE`/`DELETE FROM`), not by anything
  AST-level — a dynamically built query string without a literal keyword on the same line will
  not be reclassified and falls back to the read/pagination branch.
