import assert from "node:assert/strict";
import { test } from "node:test";
import { Primitive, Renderer } from "./chart.js";

class CountingView {
  constructor(source) {
    this.source = source;
    this.updates = 0;
  }

  update() {
    this.updates += 1;
  }
}

test("a primitive holds its chart only while attached", () => {
  const primitive = new Primitive(CountingView);
  const seen = () => [primitive._chart, primitive._series, primitive._requestUpdate];
  assert.deepEqual(seen(), [null, null, null]);
  const place = { chart: {}, series: {}, requestUpdate: () => {} };
  primitive.attached(place);
  assert.equal(primitive._chart, place.chart);
  assert.equal(primitive._series, place.series);
  assert.equal(primitive._requestUpdate, place.requestUpdate);
  primitive.detached();
  assert.deepEqual(seen(), [null, null, null]);
});

test("a primitive shows one view of its own and hands it each redraw", () => {
  const primitive = new Primitive(CountingView);
  const [view, ...others] = primitive.paneViews();
  assert.deepEqual(others, []);
  assert.equal(view.source, primitive);
  primitive.updateAllViews();
  primitive.updateAllViews();
  assert.equal(view.updates, 2);
  assert.equal(primitive.paneViews()[0], view);
});

test("a renderer draws the very data its view goes on filling", () => {
  const data = { rows: [] };
  const renderer = new Renderer(data);
  data.rows.push(1);
  assert.deepEqual(renderer._data.rows, [1]);
});
