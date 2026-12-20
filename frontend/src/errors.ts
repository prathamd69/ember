import { ApiError } from './types'
export const isAmbiguous = (e: unknown) =>
  e instanceof ApiError && (e.status === 0 || e.status >= 500)
export function claimMessage(e: unknown): string {
  if (!(e instanceof ApiError)) return 'Something went wrong. Please try again.'
  if (isAmbiguous(e))
    return 'We could not confirm whether that was saved. Check the figures before trying again; this app will not resend it automatically.'
  switch (e.code) {
    case 'INSUFFICIENT_STOCK':
      return 'That point has less stock now.'
    case 'NEED_ALREADY_COVERED':
      return 'Someone just covered this need.'
    case 'INVALID_STATE':
      return 'This claim has changed. Its actions were reloaded.'
    case 'NEED_BELOW_ZERO':
      return 'The shelter balance changed. Review the figures and try again.'
    case 'FORBIDDEN':
      return 'Your role is not allowed to do this.'
    case 'NOT_FOUND':
      return 'That record no longer exists.'
  }
  if (e.status === 422) return `Please check the entered values: ${e.message}`
  if (e.status === 409)
    return 'The server reported a conflict we do not recognise. Your request was kept for review.'
  return e.message
}
