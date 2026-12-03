import { useCallback, useEffect, useState } from "react";
import type { Route } from "./routes";
import { routePath } from "./routes";

export type PageTab = {
  key: string;
  route: Route;
  pinned: boolean;
};

const toTab = (route: Route, pinned = route.page === "home"): PageTab => ({ key: routePath(route), route, pinned });

/** Keeps route tabs independent from the sidebar so users can work across several pages. */
export function usePageTabs(route: Route, pushRoute: (next: Route) => void) {
  const [tabs, setTabs] = useState<PageTab[]>(() => {
    const home = toTab({ page: "home" }, true);
    const current = toTab(route);
    return current.key === home.key ? [home] : [home, current];
  });
  const activeKey = routePath(route);

  useEffect(() => {
    setTabs((current) => current.some((tab) => tab.key === activeKey) ? current : [...current, toTab(route)]);
  }, [activeKey, route]);

  const navigate = useCallback((next: Route) => {
    setTabs((current) => current.some((tab) => tab.key === routePath(next)) ? current : [...current, toTab(next)]);
    pushRoute(next);
  }, [pushRoute]);

  const activate = useCallback((key: string) => {
    const target = tabs.find((tab) => tab.key === key);
    if (target) pushRoute(target.route);
  }, [pushRoute, tabs]);

  const close = useCallback((key: string) => {
    const index = tabs.findIndex((tab) => tab.key === key);
    const target = tabs[index];
    if (!target || target.pinned) return;
    const nextTabs = tabs.filter((tab) => tab.key !== key);
    setTabs(nextTabs);
    if (key === activeKey) {
      const next = tabs[index - 1] ?? tabs[index + 1] ?? nextTabs[0];
      if (next) pushRoute(next.route);
    }
  }, [activeKey, pushRoute, tabs]);

  const togglePin = useCallback((key: string) => {
    if (key === routePath({ page: "home" })) return;
    setTabs((current) => {
      const next = current.map((tab) => tab.key === key ? { ...tab, pinned: !tab.pinned } : tab);
      return [...next.filter((tab) => tab.pinned), ...next.filter((tab) => !tab.pinned)];
    });
  }, []);

  const closeLeft = useCallback((key: string) => {
    const index = tabs.findIndex((tab) => tab.key === key);
    if (index < 0) return;
    const nextTabs = tabs.filter((tab, tabIndex) => tab.pinned || tabIndex >= index);
    setTabs(nextTabs);
    if (!nextTabs.some((tab) => tab.key === activeKey)) {
      const target = nextTabs.find((tab) => tab.key === key) ?? nextTabs[0];
      if (target) pushRoute(target.route);
    }
  }, [activeKey, pushRoute, tabs]);

  const closeRight = useCallback((key: string) => {
    const index = tabs.findIndex((tab) => tab.key === key);
    if (index < 0) return;
    const nextTabs = tabs.filter((tab, tabIndex) => tab.pinned || tabIndex <= index);
    setTabs(nextTabs);
    if (!nextTabs.some((tab) => tab.key === activeKey)) {
      const target = nextTabs.find((tab) => tab.key === key) ?? nextTabs[0];
      if (target) pushRoute(target.route);
    }
  }, [activeKey, pushRoute, tabs]);

  const closeOthers = useCallback((key: string) => {
    const nextTabs = tabs.filter((tab) => tab.pinned || tab.key === key);
    setTabs(nextTabs);
    if (key !== activeKey) {
      const target = nextTabs.find((tab) => tab.key === key);
      if (target) pushRoute(target.route);
    }
  }, [activeKey, pushRoute, tabs]);

  const closeAll = useCallback(() => {
    const home = toTab({ page: "home" }, true);
    setTabs([home]);
    if (activeKey !== home.key) pushRoute(home.route);
  }, [activeKey, pushRoute]);

  const reload = useCallback((key = activeKey) => {
    const target = tabs.find((tab) => tab.key === key);
    if (target) pushRoute(target.route);
  }, [activeKey, pushRoute, tabs]);

  return { tabs, activeKey, navigate, activate, close, togglePin, closeLeft, closeRight, closeOthers, closeAll, reload };
}
