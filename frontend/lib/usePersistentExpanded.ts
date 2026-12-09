"use client";

import { useEffect, useState } from "react";

export function usePersistentExpanded(storageKey: string) {
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    try {
      setExpanded(
        localStorage.getItem(storageKey) === "true"
      );
    } catch {
      setExpanded(false);
    }
  }, [storageKey]);

  function toggle() {
    const next = !expanded;
    setExpanded(next);

    try {
      localStorage.setItem(storageKey, String(next));
    } catch {
      // Toggle still works without persistent storage.
    }
  }

  return { expanded, toggle };
}