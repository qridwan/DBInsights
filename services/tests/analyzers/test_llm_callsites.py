"""Call-site discovery (M9.2): the heuristic that decides what is worth asking the Discoverer
agent about at all. Every category it is supposed to surface gets a positive and a negative
case, the same convention `fixtures/` uses for the deterministic rules."""

from pathlib import Path

from analyzers.llm.callsites import find_call_sites


def write(tmp_path: Path, relpath: str, content: str) -> None:
    path = tmp_path / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def single_line_windows_for(tmp_path: Path, relpath: str) -> list:
    """Windows whose span is exactly one line, for a given file — the shape only the in-loop
    (N+1) branch adds (see test_llm_cross_orm_fixtures.py's identical helper)."""
    return [
        w for w in find_call_sites(tmp_path) if w.file == relpath and w.start_line == w.end_line
    ]


def test_a_call_inside_a_loop_is_flagged_as_an_n_plus_one_candidate(tmp_path):
    write(
        tmp_path,
        "src/orders.ts",
        """\
async function listOrderItems(orders) {
  const items = [];
  for (const o of orders) {
    const item = await db.orderItem.findFirst({ where: { orderId: o.id } });
    items.push(item);
  }
  return items;
}
""",
    )
    windows = find_call_sites(tmp_path)
    assert any(
        "findFirst" in w.call_text and w.enclosing_function == "listOrderItems" for w in windows
    )


def test_the_same_call_outside_a_loop_is_not_an_n_plus_one_candidate(tmp_path):
    write(
        tmp_path,
        "src/orders.ts",
        """\
async function getOneOrderItem(id) {
  return await db.orderItem.findFirst({ where: { id }, take: 1 });
}
""",
    )
    windows = find_call_sites(tmp_path)
    # findFirst is not a _CALL_VERB match (only specific verbs are), so nothing at all here.
    assert windows == []


def test_a_read_with_no_pagination_bound_is_flagged(tmp_path):
    write(
        tmp_path,
        "src/users.ts",
        """\
async function listUsers() {
  return await db.user.findMany({ where: { active: true } });
}
""",
    )
    windows = find_call_sites(tmp_path)
    assert any("findMany" in w.call_text and w.enclosing_function == "listUsers" for w in windows)


def test_a_read_with_a_pagination_bound_nearby_is_not_flagged(tmp_path):
    write(
        tmp_path,
        "src/users.ts",
        """\
async function listUsersPaged() {
  return await db.user.findMany({ take: 10, where: { active: true } });
}
""",
    )
    assert find_call_sites(tmp_path) == []


def test_an_unbounded_bulk_mutation_is_flagged(tmp_path):
    write(
        tmp_path,
        "src/cleanup.ts",
        """\
async function purgeOldUsers() {
  await db.user.deleteMany({});
}
""",
    )
    windows = find_call_sites(tmp_path)
    assert any("deleteMany" in w.call_text for w in windows)


def test_a_bulk_mutation_with_a_where_clause_is_not_flagged(tmp_path):
    write(
        tmp_path,
        "src/cleanup.ts",
        """\
async function purgeOldUsers() {
  await db.user.deleteMany({ where: { active: false } });
}
""",
    )
    assert find_call_sites(tmp_path) == []


def test_two_sequential_awaited_reads_with_no_promise_all_are_paired(tmp_path):
    write(
        tmp_path,
        "src/report.ts",
        """\
async function buildReport() {
  const user = await db.user.findMany({ take: 1 });
  const orders = await db.order.findMany({ take: 1 });
  return { user, orders };
}
""",
    )
    windows = find_call_sites(tmp_path)
    assert len(windows) == 1
    assert "user.findMany" in windows[0].call_text
    assert "order.findMany" in windows[0].call_text


def test_a_promise_all_between_two_awaits_prevents_pairing(tmp_path):
    write(
        tmp_path,
        "src/report.ts",
        """\
async function buildReportFast() {
  const a = await db.user.findMany({ take: 1 });
  await Promise.all([]);
  const b = await db.order.findMany({ take: 1 });
  return { a, b };
}
""",
    )
    assert find_call_sites(tmp_path) == []


def test_a_raw_sql_delete_with_no_where_is_flagged(tmp_path):
    write(tmp_path, "migrations/bad.sql", "DELETE FROM users;\n")
    windows = find_call_sites(tmp_path)
    assert any("DELETE FROM users" in w.call_text for w in windows)


def test_a_raw_sql_delete_with_a_where_clause_is_not_flagged(tmp_path):
    write(tmp_path, "migrations/good.sql", "DELETE FROM users WHERE id = 1;\n")
    assert find_call_sites(tmp_path) == []


def test_node_modules_is_never_scanned(tmp_path):
    write(
        tmp_path,
        "node_modules/some-pkg/index.ts",
        """\
async function f(xs) {
  for (const x of xs) { await db.thing.findFirst({ where: { id: x } }); }
}
""",
    )
    assert find_call_sites(tmp_path) == []


def test_max_windows_bounds_the_result(tmp_path):
    for n in range(5):
        write(tmp_path, f"migrations/bad{n}.sql", "DELETE FROM users;\n")
    assert len(find_call_sites(tmp_path, max_windows=2)) == 2


def test_discovery_is_deterministic(tmp_path):
    write(
        tmp_path,
        "src/users.ts",
        "async function listUsers() {\n"
        "  return await db.user.findMany({ where: { active: true } });\n"
        "}\n",
    )
    write(tmp_path, "migrations/bad.sql", "DELETE FROM users;\n")
    first = find_call_sites(tmp_path)
    second = find_call_sites(tmp_path)
    assert first == second


def test_a_schema_excerpt_is_attached_when_an_identifier_matches(tmp_path):
    write(
        tmp_path,
        "src/orders.ts",
        """\
async function listOrders() {
  return await db.orders.findMany({ where: { userId: 5 } });
}
""",
    )
    schema_text = (
        "CREATE TABLE orders (id int, user_id int);\n"
        "CREATE INDEX idx_orders_user ON orders(user_id);"
    )
    windows = find_call_sites(tmp_path, schema_text=schema_text)
    assert any(
        "schema context" in w.window_text and "orders" in w.window_text.lower() for w in windows
    )


def test_typeorm_style_criteria_based_mutations_are_covered(tmp_path):
    write(
        tmp_path,
        "src/cleanup.ts",
        "async function purge() {\n  await orderRepo.delete({});\n}\n",
    )
    windows = find_call_sites(tmp_path)
    assert any("orderRepo.delete" in w.call_text for w in windows)


def test_entity_based_save_and_remove_are_not_treated_as_unbounded_mutations(tmp_path):
    write(
        tmp_path,
        "src/cleanup.ts",
        "async function archive(order) {\n  await orderRepo.save(order);\n}\n",
    )
    # .save() acts on the given entity, not a filter: there is nothing "unbounded" about it.
    assert find_call_sites(tmp_path) == []


def test_findby_and_findoneby_are_recognized_reads(tmp_path):
    write(
        tmp_path,
        "src/users.ts",
        "async function byEmail(email) {\n  return await userRepo.findOneBy({ email });\n}\n",
    )
    windows = find_call_sites(tmp_path)
    assert any("findOneBy" in w.call_text for w in windows)


def test_a_bundled_vendor_file_under_public_is_never_scanned(tmp_path):
    # Found against a real Laravel project (M9.7): a Webpack-Mix bundle of jQuery/Bootstrap in
    # public/js/app.js matched the verb heuristic on generic .remove()/.update() calls that have
    # nothing to do with a database.
    write(
        tmp_path,
        "public/js/app.js",
        """\
function deactivate(button, xs) {
  for (const x of xs) {
    button.classList.remove(x);
    _.update(x, 'a.b', (n) => n * n);
  }
}
""",
    )
    assert find_call_sites(tmp_path) == []


def test_vendor_and_static_directories_are_never_scanned(tmp_path):
    for relpath in ("vendor/pkg/lib.js", "static/bundle.js", ".yarn/releases/yarn-4.12.0.cjs"):
        write(
            tmp_path,
            relpath,
            "async function f(xs) {\n"
            "  for (const x of xs) { await db.thing.findFirst({ where: { id: x } }); }\n"
            "}\n",
        )
    assert find_call_sites(tmp_path) == []


# ---------------------------------------------------------------------------
# Cross-language coverage (M9.7): PHP, Python, Rust, C — found necessary after a real,
# non-JS/TS project came back with zero windows for a reason that turned out to be "this
# heuristic only ever looked at JavaScript," not "there was nothing to find."
# ---------------------------------------------------------------------------


def test_php_eloquent_n_plus_one_in_a_foreach_loop(tmp_path):
    write(
        tmp_path,
        "app/Services/OrderService.php",
        """\
<?php
function ordersPerUser($users) {
    $result = [];
    foreach ($users as $user) {
        $result[] = Order::where('user_id', $user->id)->paginate(10);
    }
    return $result;
}
""",
    )
    windows = single_line_windows_for(tmp_path, "app/Services/OrderService.php")
    assert any("paginate" in w.call_text for w in windows)


def test_php_eloquent_unbounded_mutation_and_its_near_miss(tmp_path):
    write(
        tmp_path,
        "bad.php",
        "<?php\nfunction clearAll() {\n    Order::query()->delete();\n}\n",
    )
    write(
        tmp_path,
        "good.php",
        "<?php\nfunction clearCancelled() {\n"
        "    Order::where('status', 'cancelled')->delete();\n"
        "}\n",
    )
    windows = find_call_sites(tmp_path)
    flagged = {w.file for w in windows if "delete" in w.call_text}
    assert "bad.php" in flagged
    assert "good.php" not in flagged


def test_python_django_n_plus_one_in_a_for_loop(tmp_path):
    write(
        tmp_path,
        "app/services.py",
        """\
def orders_per_user(users):
    result = []
    for user in users:
        result.append(Order.objects.filter(user_id=user.id).values_list('id'))
    return result
""",
    )
    windows = single_line_windows_for(tmp_path, "app/services.py")
    assert any(
        "values_list" in w.call_text and w.enclosing_function == "orders_per_user" for w in windows
    )


def test_python_indentation_correctly_scopes_a_loop_to_its_own_function(tmp_path):
    write(
        tmp_path,
        "app/services.py",
        """\
def with_loop(users):
    for user in users:
        return Order.objects.filter(user_id=user.id).values_list('id')


def without_loop():
    return Order.objects.filter(status='open').values_list('id')
""",
    )
    windows = find_call_sites(tmp_path)
    in_loop = {w.enclosing_function for w in windows if w.start_line == w.end_line}
    assert "with_loop" in in_loop
    assert "without_loop" not in in_loop


def test_python_sqlalchemy_unbounded_mutation_and_its_near_miss(tmp_path):
    write(
        tmp_path,
        "bad.py",
        "def clear_all(session):\n    session.query(Order).delete()\n",
    )
    write(
        tmp_path,
        "good.py",
        # .limit() is not idiomatic before .delete() in real code; it is here purely to keep
        # this line from also tripping the separate missing-pagination heuristic (.filter_by()
        # is legitimately a read signal there too), isolating the one behavior under test.
        "def clear_cancelled(session):\n"
        "    session.query(Order).filter_by(status='cancelled').limit(1).delete()\n",
    )
    windows = find_call_sites(tmp_path)
    flagged = {w.file for w in windows if "delete" in w.call_text}
    assert "bad.py" in flagged
    assert "good.py" not in flagged


def test_rust_sqlx_n_plus_one_in_a_for_loop(tmp_path):
    write(
        tmp_path,
        "src/orders.rs",
        """\
async fn orders_per_user(users: Vec<User>) -> Vec<Order> {
    let mut result = Vec::new();
    for user in users {
        let rows = sqlx::query_as::<_, Order>("SELECT * FROM orders WHERE user_id = $1")
            .bind(user.id)
            .fetch_all(&pool)
            .await;
        result.extend(rows.unwrap());
    }
    result
}
""",
    )
    windows = single_line_windows_for(tmp_path, "src/orders.rs")
    assert any(
        "fetch_all" in w.call_text and w.enclosing_function == "orders_per_user" for w in windows
    )


def test_c_libpq_unbounded_mutation_and_its_near_miss(tmp_path):
    write(
        tmp_path,
        "bad.c",
        'void clear_all(PGconn *conn) {\n    PQexec(conn, "DELETE FROM orders");\n}\n',
    )
    write(
        tmp_path,
        "good.c",
        "void clear_cancelled(PGconn *conn) {\n"
        "    PQexec(conn, \"DELETE FROM orders WHERE status = 'cancelled'\");\n"
        "}\n",
    )
    windows = find_call_sites(tmp_path)
    flagged = {w.file for w in windows if "PQexec" in w.call_text}
    assert "bad.c" in flagged
    assert "good.c" not in flagged


def test_a_signature_with_the_brace_on_its_own_line_is_still_recognized(tmp_path):
    # PSR-12 (PHP) and Allman style (C/C++): the opening brace sits alone on the line after the
    # signature. Found against a real Laravel project (M9.7) whose controllers came back with
    # no enclosing function at all for exactly this reason.
    write(
        tmp_path,
        "app/Http/Controllers/CartController.php",
        """\
<?php
class CartController
{
    public function destroy($id)
    {
        $cart = Cart::find($id);
        if ($cart) {
            $cart->delete();
        }
    }
}
""",
    )
    windows = find_call_sites(tmp_path)
    assert any(w.enclosing_function == "destroy" for w in windows)
