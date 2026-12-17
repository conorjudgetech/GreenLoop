import { ApiError } from '../api'
import { Working } from './Ring'

export function Loading() {
  return (
    <div role="status" aria-label="Loading" className="flex min-h-[40vh] items-center justify-center">
      <Working size={34} />
    </div>
  )
}

export function ErrorNote({ error, retry }: { error: unknown; retry?: () => void }) {
  const text = error instanceof ApiError ? error.message : 'Something went wrong. Please try again.'
  return (
    <div role="alert" className="rounded-2xl bg-[#FBEDE8] p-4 text-[15px] text-[#7A2E17]">
      <p className="m-0">{text}</p>
      {retry && <button type="button" onClick={retry} className="mt-1 min-h-11 font-semibold underline">Try again</button>}
    </div>
  )
}
