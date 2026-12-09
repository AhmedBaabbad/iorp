import {useLayoutEffect, type RefObject} from "react";

export function useFloatingLayer(
  open: boolean,
  anchorRef: RefObject<HTMLElement | null>,
  popupRef: RefObject<HTMLElement | null>,
  matchWidth = false,
  preferredHeight = 300,
) {
  useLayoutEffect(() => {
    const anchor = anchorRef.current;
    const popup = popupRef.current;
    if (!open || !anchor || !popup) return;

    const viewport = window.visualViewport;
    const position = () => {
      const rect = anchor.getBoundingClientRect();
      const margin = 8;
      const gap = 4;
      const viewportX = viewport?.offsetLeft ?? 0;
      const viewportY = viewport?.offsetTop ?? 0;
      let left = viewportX + margin;
      let right = viewportX + (viewport?.width ?? window.innerWidth) - margin;
      const sidebarElement = document.querySelector(".iorp-sidebar");
      const sidebar = sidebarElement?.getBoundingClientRect();
      const rtl = getComputedStyle(anchor).direction === "rtl";
      if (sidebar && sidebar.width && sidebar.height) {
        const inSidebar = sidebarElement?.contains(anchor);
        const canOpenBesideSidebar = right - left - sidebar.width >= 180;
        if (sidebar.right <= rect.left || (inSidebar && canOpenBesideSidebar && !rtl)) {
          left = Math.max(left, sidebar.right + margin);
        }
        if (sidebar.left >= rect.right || (inSidebar && canOpenBesideSidebar && rtl)) {
          right = Math.min(right, sidebar.left - margin);
        }
      }

      const availableWidth = Math.max(0, right - left);
      popup.style.maxWidth = `${availableWidth}px`;
      if (matchWidth) popup.style.width = `${Math.min(rect.width, availableWidth)}px`;
      const width = popup.getBoundingClientRect().width;
      const preferredLeft = matchWidth || rtl ? rect.left : rect.right - width;
      const below = viewportY + (viewport?.height ?? window.innerHeight) - margin - rect.bottom - gap;
      const above = rect.top - gap - viewportY - margin;
      const wantedHeight = Math.min(preferredHeight, popup.scrollHeight + 2);
      const flip = below < wantedHeight && above > below;
      const height = Math.max(0, Math.min(preferredHeight, flip ? above : below));

      Object.assign(popup.style, {
        left: `${Math.max(left, Math.min(preferredLeft, right - width))}px`,
        top: `${flip ? rect.top - gap - Math.min(height, wantedHeight) : rect.bottom + gap}px`,
        maxHeight: `${height}px`,
      });
    };
    if (popup.hasAttribute("popover")) popup.showPopover?.();
    position();
    window.addEventListener("scroll", position, true);
    window.addEventListener("resize", position);
    viewport?.addEventListener("scroll", position);
    viewport?.addEventListener("resize", position);
    const observer = typeof ResizeObserver === "undefined" ? undefined : new ResizeObserver(position);
    observer?.observe(anchor);
    observer?.observe(popup);
    return () => {
      observer?.disconnect();
      window.removeEventListener("scroll", position, true);
      window.removeEventListener("resize", position);
      viewport?.removeEventListener("scroll", position);
      viewport?.removeEventListener("resize", position);
      if (popup.hasAttribute("popover")) popup.hidePopover?.();
    };
  }, [open, anchorRef, popupRef, matchWidth, preferredHeight]);
}
