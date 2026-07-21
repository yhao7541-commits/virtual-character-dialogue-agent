import { useEffect, useState } from "react";

type CompanionWaitingBubbleProps = {
  companionName: string;
};

export function CompanionWaitingBubble({
  companionName
}: CompanionWaitingBubbleProps) {
  const messages = [
    `${companionName}在认真听`,
    "慢慢说，我在这里",
    "正在为你整理回应"
  ];
  const [messageIndex, setMessageIndex] = useState(0);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setMessageIndex((current) => (current + 1) % messages.length);
    }, 4200);
    return () => window.clearInterval(timer);
  }, [messages.length]);

  return (
    <article className="companion-waiting-bubble">
      <span className="visually-hidden" role="status">
        AI 正在回应
      </span>
      <span aria-hidden="true" className="companion-waiting-bubble__copy">
        {messages[messageIndex]}
      </span>
      <span aria-hidden="true" className="companion-waiting-bubble__pulse" />
    </article>
  );
}
