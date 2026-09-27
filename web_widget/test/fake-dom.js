"use strict";
// DOM mínimo para los tests (sin jsdom): lo justo que usa jarvis-voice.js.

class FakeElement {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attributes = {};
    this.className = "";
    this._text = "";
    this.listeners = {};
  }
  get textContent() {
    return this._text + this.children.map((c) => c.textContent).join("");
  }
  set textContent(v) {
    this._text = String(v);
    this.children = [];
  }
  setAttribute(k, v) {
    this.attributes[k] = String(v);
  }
  getAttribute(k) {
    return k in this.attributes ? this.attributes[k] : null;
  }
  appendChild(c) {
    this.children.push(c);
    c.parentNode = this;
    return c;
  }
  addEventListener(type, fn) {
    (this.listeners[type] ||= []).push(fn);
  }
  dispatch(type) {
    (this.listeners[type] || []).forEach((fn) => fn({ type }));
  }
  click() {
    this.dispatch("click");
  }
  querySelectorAll(cls) {
    // solo ".clase"
    const name = cls.replace(/^\./, "");
    const out = [];
    const walk = (n) => {
      n.children.forEach((c) => {
        if (c.className.split(/\s+/).includes(name)) out.push(c);
        walk(c);
      });
    };
    walk(this);
    return out;
  }
  querySelector(cls) {
    return this.querySelectorAll(cls)[0] || null;
  }
}

function createDocument() {
  const head = new FakeElement("head");
  const body = new FakeElement("body");
  return {
    head,
    body,
    readyState: "complete",
    baseURI: "https://estudio.example.com/",
    currentScript: null,
    createElement: (tag) => new FakeElement(tag),
    addEventListener() {},
  };
}

module.exports = { FakeElement, createDocument };
