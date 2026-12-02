import { ModelSettings } from "./components/ModelSettings";
import { EmailSettings } from "./components/EmailSettings";
export default function SettingsPage() {
  return (
    <main className="settings-page min-h-0 flex-1 overflow-y-auto p-8">
      <ModelSettings />
      <EmailSettings />
    </main>
  );
}
