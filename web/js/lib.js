// Single place that wires Preact + htm, so components import from here.
import { h, render } from "preact";
import htm from "htm";

export { h, render };
export { useState, useEffect, useRef, useMemo, useCallback } from "preact/hooks";
export const html = htm.bind(h);
