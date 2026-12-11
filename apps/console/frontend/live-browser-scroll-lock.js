// Keep the live browser action list at the operator's position while new steps arrive.
// shortcut: the current release ships only the compiled ActionList bundle; remove this shim when its source is rebuilt here.
(() => {
  const scrollIntoView = Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView = function (options) {
    if (this.matches?.('[role="option"][aria-current="true"]')
        && this.closest?.('[role="listbox"]')) return;
    return scrollIntoView.call(this, options);
  };
})();
