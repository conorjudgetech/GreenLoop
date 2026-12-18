import { collectionText } from './Settings'

describe('collectionText', () => {
  it('names one or two days in full and three or more in short, with no comma before the last', () => {
    expect(collectionText('3', '16:00')).toBe('Thursdays at 16:00')
    expect(collectionText('3,1', '10:30')).toBe('Tuesdays and Thursdays at 10:30')
    expect(collectionText('0,2,4', '08:00')).toBe('Mon, Wed and Fri at 08:00')
  })
})
