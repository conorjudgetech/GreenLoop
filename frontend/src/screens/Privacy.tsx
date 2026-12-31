import { HEADER, Wordmark } from '../ui/Shell'

const CONTACT = 'greenloop-support@googlegroups.com'

const SECTIONS: [string, string[], 'list'?][] = [
  ['Information we collect', [
    'Account details: business name, email address, password (stored as a bcrypt hash), address and, optionally, a phone number and photo.',
    'Activity: listings, photos, requests, deals and orders.',
    'Devices: passkey public keys, push notification subscriptions and bin scale readings.',
    'Payments: card brand and last four digits only. Card details are handled by Stripe.',
    'Usage: pages viewed and the size of AI requests, with no identifiers or content.',
  ], 'list'],
  ['How we use it', [
    'We use it to run your account: matching listings with requests, taking payments, arranging collection or delivery and sending order emails.',
  ]],
  ['Google and Microsoft sign-in', [
    'If you sign in with Google or Microsoft, we receive your name, email address and account identifier. We use them to create your account and sign you in.',
  ]],
  ['Sharing', [
    'We share only the data each service needs with Microsoft Azure (hosting, Ireland), Azure OpenAI and Google Gemini (AI), Stripe (payments), Square (till connection), Gophr (couriers), Brevo (email), Photon by Komoot (address search) and OpenFreeMap (maps). If you turn on notifications, the maker of your browser (Apple, Google, Microsoft or Mozilla) delivers them and cannot read them. We do not sell personal data or use it for advertising.',
  ]],
  ['Cookies', [
    'Your session is stored in your browser. One short-lived cookie is used during Google or Microsoft sign-in.',
  ]],
  ['Retention', [
    'Data is kept until you delete your account. Resetting the demonstration removes all accounts except the demonstration ones.',
  ]],
  ['Your rights', [
    'You can download your data or delete your account in Settings. Deleting removes your contact details, credentials, devices and connections. Past deals remain under “Deleted business”.',
  ]],
]

export function Privacy() {
  return (
    <div className="flex min-h-dvh flex-col bg-canvas pt-[env(safe-area-inset-top)]">
      <header className={HEADER}>
        <Wordmark to="/" />
      </header>
      <main className="mx-auto w-full max-w-[680px] px-5 pb-16 pt-6 text-[16px] leading-[25px]">
        <h1 className="font-display text-[32px] font-bold leading-[38px] tracking-[-0.02em]">Privacy</h1>
        <p className="mt-3 text-mute">This page explains what GreenLoop collects and how it is used.</p>
        {SECTIONS.map(([title, lines, list]) => (
          <section key={title} className="mt-7">
            <h2 className="font-display text-[19px] font-bold leading-[26px]">{title}</h2>
            {list
              ? <ul className="mt-2 grid list-disc gap-1.5 pl-5">{lines.map((line) => <li key={line}>{line}</li>)}</ul>
              : lines.map((line) => <p key={line} className="mt-2">{line}</p>)}
          </section>
        ))}
        <section className="mt-7">
          <h2 className="font-display text-[19px] font-bold leading-[26px]">Contact</h2>
          <p className="mt-2"><a href={`mailto:${CONTACT}`} className="font-semibold text-brand">{CONTACT}</a></p>
        </section>
      </main>
    </div>
  )
}
