import { createElement } from "react";
import { createRoot } from "react-dom/client";
import { Isoflow } from "fossflow";

export function mountFossflow(container, props) {
  const root = createRoot(container);
  root.render(createElement(Isoflow, props));
  return { destroy: () => root.unmount() };
}
