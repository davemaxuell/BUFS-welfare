'use strict';

/** The DOM surface answer-view.js may use. Anything else (innerHTML, classList, style) is undefined here and throws. */
class FakeElement {
  constructor(tagName) {
    this.nodeType = 1;
    this.tagName = tagName;
    this.attributes = new Map();
    this.childNodes = [];
    this.listeners = new Map();
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  addEventListener(type, listener) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  removeEventListener(type, listener) {
    this.listeners.set(type, (this.listeners.get(type) ?? []).filter((known) => known !== listener));
  }

  /** What a user gesture does: calls every listener now registered for `type`. */
  dispatch(type, event = {}) {
    for (const listener of this.listeners.get(type) ?? []) listener(event);
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }

  append(...nodes) {
    for (const node of nodes) {
      if (typeof node === 'string') throw new Error('append() of a bare string: use createTextNode');
      this.childNodes.push(node);
    }
  }

  get textContent() {
    return this.childNodes.map((node) => node.textContent).join('');
  }

  get children() {
    return this.childNodes.filter((node) => node.nodeType === 1);
  }

  descendants() {
    return this.children.flatMap((child) => [child, ...child.descendants()]);
  }
}

class FakeText {
  constructor(data) {
    this.nodeType = 3;
    this.data = data;
  }

  get textContent() {
    return this.data;
  }
}

function fakeDocument() {
  return {
    createElement: (tag) => new FakeElement(tag.toLowerCase()),
    createTextNode: (data) => new FakeText(String(data)),
  };
}

/** A page `icon()` stand-in: an svg holding a use element, like the real sprite reference. */
function fakeIcon(document) {
  return (name) => {
    const svg = document.createElement('svg');
    svg.setAttribute('class', 'icon');
    svg.setAttribute('aria-hidden', 'true');
    const use = document.createElement('use');
    use.setAttribute('href', `#i-${name}`);
    svg.append(use);
    return svg;
  };
}

module.exports = { fakeDocument, fakeIcon, FakeElement };
