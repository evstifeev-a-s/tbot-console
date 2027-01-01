// Основа своих рисунков поверх графика LightweightCharts (плагины серии).
// Наследник даёт класс вида с update() и renderer() и сам решает, какие данные хранить.

export class Renderer {
  constructor(data) {
    this._data = data;
  }
}

export class Primitive {
  constructor(View) {
    this._chart = null;
    this._series = null;
    this._requestUpdate = null;
    this._view = new View(this);
  }

  attached({ chart, series, requestUpdate }) {
    this._chart = chart;
    this._series = series;
    this._requestUpdate = requestUpdate;
  }

  detached() {
    this._chart = null;
    this._series = null;
    this._requestUpdate = null;
  }

  updateAllViews() {
    this._view.update();
  }

  paneViews() {
    return [this._view];
  }
}
