import { ArrowLeftRight } from "lucide-react";
import { useApp } from "../../stores/app";

/** "Switch": the chat and the Orchestrator side by side in one window. Nothing is closed: a chat that is answering keeps going (its connection lives in the app's store) and a pipeline keeps
 *  running on the backend; coming back shows both as they are. A dot says the chat is busy while you are in the Orchestrator. */
export function ViewSwitch({ to }: { to: "chat" | "orchestrator" }) {
  const { setView, running } = useApp();
  const toChat = to === "chat";
  return (
    <div className="border-t border-border px-2 pt-2">
      <button type="button" data-testid={`switch-to-${to}`} onClick={() => setView(to)}
        title={toChat ? "Go to the chat. The Orchestrator keeps running." : "Go to the Orchestrator. A chat that is answering keeps going."}
        className="inline-flex h-9 w-full cursor-pointer items-center justify-start gap-1.5 rounded-md px-3 text-sm font-medium outline-none hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-accent">
        <ArrowLeftRight size={15} />Switch to {toChat ? "Chat" : "Orchestrator"}
        {toChat && running && <span className="ml-auto flex items-center gap-1 text-[10px] font-normal text-accent" data-testid="switch-chat-busy"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />chat running</span>}
      </button>
    </div>
  );
}
