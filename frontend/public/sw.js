// Source: https://developer.mozilla.org/en-US/docs/Web/API/ServiceWorkerRegistration/showNotification
self.addEventListener('push', (event) => {
  const note = event.data ? event.data.json() : { title: 'GreenLoop' }
  event.waitUntil(self.registration.showNotification(note.title, { body: note.body, icon: '/icon-192.png', data: { url: note.url || '/home' } }))
})

// See also: https://developer.mozilla.org/en-US/docs/Web/API/Clients/openWindow
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = new URL(event.notification.data.url, self.location.origin).href
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((open) => {
    const here = open.find((client) => client.url.startsWith(self.location.origin))
    return here ? here.navigate(url).then((client) => (client || here).focus()) : self.clients.openWindow(url)
  }))
})
