const express = require("express");
const { Store, log } = require("./store");
const app = express();
const store = new Store();

function guard(req, res, next) { log(req); next(); }

app.get("/orders/:id", guard, (req, res) => res.json(store.load(req.params.id)));
axios.get("/not-a-route", guard);
