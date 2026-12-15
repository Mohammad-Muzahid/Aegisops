class Store {
  load(id) { return this.read(id); }
  read(id) { return id; }
}
function audit(x) { return x; }
module.exports = { Store, log: audit };
