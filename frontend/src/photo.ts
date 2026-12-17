// Source: https://developers.openai.com/api/docs/guides/images-vision#calculating-costs
// Source: https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/gpt-with-vision#configure-image-detail-level
const LONGEST = 1600
export const QUALITY = 0.85
const LARGE = 1024 * 1024

function jpegName(name: string) {
  return `${name.replace(/\.[^.]*$/, '') || 'photo'}.jpg`
}

export async function shrink(file: File): Promise<File> {
  try {
    // Source: https://developer.mozilla.org/en-US/docs/Web/API/Window/createImageBitmap#imageorientation
    const picture = await createImageBitmap(file, { imageOrientation: 'from-image' }).catch(() => createImageBitmap(file))
    const longer = Math.max(picture.width, picture.height)
    if (longer <= LONGEST && file.size <= LARGE) {
      picture.close()
      return file
    }
    const scale = Math.min(1, LONGEST / longer)
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(picture.width * scale)
    canvas.height = Math.round(picture.height * scale)
    const pen = canvas.getContext('2d')
    if (!pen) return file
    pen.fillStyle = '#fff'
    pen.fillRect(0, 0, canvas.width, canvas.height)
    pen.imageSmoothingQuality = 'high'
    pen.drawImage(picture, 0, 0, canvas.width, canvas.height)
    picture.close()
    const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/jpeg', QUALITY))
    if (!blob) return file
    return new File([blob], jpegName(file.name), { type: 'image/jpeg' })
  } catch {
    return file
  }
}
