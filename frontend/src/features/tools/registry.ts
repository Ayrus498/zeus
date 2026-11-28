import { Globe } from "lucide-react";
import type { ComponentType } from "react";
import { BrowserTool } from "./browser/BrowserTool";

/** A tool is a panel that lives in a tab of the right pane. To add one: create `features/tools/<name>/`, export its panel, add an entry here, and add its id to `RightTab`
 *  in stores/app.ts. Other code opens it by selecting that tab (`useApp.getState().setRightTab(id)`). */
export interface Tool {
  id: "browser";                                                  // keep in step with RightTab
  label: string;
  icon: typeof Globe;
  Panel: ComponentType;
  /** The panel needs the whole height of the right pane (no file editor below it). */
  fullHeight?: boolean;
}

export const TOOLS: Tool[] = [
  { id: "browser", label: "Browser", icon: Globe, Panel: BrowserTool, fullHeight: true },
];
