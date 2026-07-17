import type { ReactElement } from "react";

import { VoiceConsent } from "./VoiceConsent";

const renderedConsent: ReactElement = (
  <VoiceConsent checked={false} onChange={(_checked: boolean) => {}} />
);

void renderedConsent;
