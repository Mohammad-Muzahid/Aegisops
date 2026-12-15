const { log } = require("./store");

async function nightly(rows) {
  const { Store } = await import("./store.js");
  const first = pick((row) => row.late, rows);
  return new Store().load(first);
}
function pick(test, rows) { log(rows); return rows.find(test); }
module.exports = nightly;
