import { useEffect, useState } from "react";
import { parseRoute, routePath, type Route } from "./routes";

/** Current route plus a navigate() that updates the URL. Back/forward buttons are followed. */
export function useRoute() {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.pathname));
  const navigate = (next: Route) => {
    setRoute(next);
    window.history.pushState(null, "", routePath(next));
  };
  useEffect(() => {
    const onPopState = () => setRoute(parseRoute(window.location.pathname));
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);
  return { route, navigate };
}
