import { Link, Navigate } from 'react-router-dom'
import { token } from '../api'
import { HEADER, Wordmark } from '../ui/Shell'
import { Btn } from '../ui/kit'

export function Landing() {
  if (token.get()) return <Navigate to="/home" replace />
  return (
    <div className="flex min-h-dvh flex-col bg-canvas pt-[env(safe-area-inset-top)]">
      <header className={HEADER}>
        <Wordmark to="/" />
      </header>
      <main className="gl-rise mx-auto flex w-full max-w-[680px] flex-1 flex-col items-center justify-center px-5 pb-[12vh] text-center">
        <h1 className="font-display text-[32px] font-bold leading-[38px] tracking-[-0.02em] [text-wrap:balance] md:text-[40px] md:leading-[46px]">Pass on what you don’t need.</h1>
        <p className="mt-3 max-w-[440px] text-[17px] leading-6 text-mute [text-wrap:balance] md:text-[19px] md:leading-[27px]">The circular economy marketplace for businesses, organisations and people.</p>
        <div className="mt-8 grid w-full max-w-[320px] gap-3">
          <Btn to="/register" className="h-[52px] text-[17px]">Create account</Btn>
          <Btn to="/login" kind="sec" className="h-[52px] text-[17px]">Sign in</Btn>
        </div>
        <Link to="/bags" className="mt-6 flex h-11 items-center text-[16px] font-semibold text-brand no-underline">See today’s bags</Link>
      </main>
      <footer className="flex justify-center pb-[max(env(safe-area-inset-bottom),16px)]">
        <Link to="/privacy" className="flex h-11 items-center text-[14px] text-mute">Privacy</Link>
      </footer>
    </div>
  )
}
