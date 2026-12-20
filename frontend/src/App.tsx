import { useEffect, type ReactElement } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './api'
import { AdminScreen } from './screens/Admin'
import { RequireAuth } from './auth'
import { Login, Register, SignedIn } from './screens/Auth'
import { BagPage, BagScreen, BagsScreen, OrderPage } from './screens/Bags'
import { ActivityScreen } from './screens/Activity'
import { BrowseScreen, ItemScreen } from './screens/Browse'
import { BusinessScreen } from './screens/Business'
import { DealScreen, HistoryScreen, PassScreen } from './screens/Deal'
import { HomeScreen } from './screens/Home'
import { Landing } from './screens/Landing'
import { NewScreen } from './screens/New'
import { Privacy } from './screens/Privacy'
import { PublicListing } from './screens/Public'
import { RequestScreen } from './screens/Request'
import { RoundScreen } from './screens/Round'
import { ScanScreen } from './screens/Scan'
import { SettingsScreen } from './screens/Settings'

const SIGNED_IN: [string, ReactElement][] = [
  ['/home', <HomeScreen />],
  ['/new', <NewScreen />],
  ['/deals/:id', <DealScreen />],
  ['/deals/:id/history', <HistoryScreen />],
  ['/deals/:id/pass', <PassScreen />],
  ['/scan/bags/:bag', <ScanScreen />],
  ['/scan/:id', <ScanScreen />],
  ['/round/:day', <RoundScreen />],
  ['/browse', <BrowseScreen />],
  ['/browse/:id', <ItemScreen />],
  ['/listings/:id', <ItemScreen />],
  ['/businesses/:id', <BusinessScreen />],
  ['/admin', <AdminScreen />],
  ['/requests/:id', <RequestScreen />],
  ['/impact', <ActivityScreen />],
  ['/settings', <SettingsScreen />],
  ['/bag/:id', <BagScreen />],
]

export function App() {
  const { pathname } = useLocation()
  useEffect(() => { api.seen(pathname).catch(() => undefined) }, [pathname])
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/privacy" element={<Privacy />} />
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/signed-in" element={<SignedIn />} />
      <Route path="/p/:id" element={<PublicListing />} />
      <Route path="/bags" element={<BagsScreen />} />
      <Route path="/bags/:id" element={<BagPage />} />
      <Route path="/orders/:token" element={<OrderPage />} />
      {SIGNED_IN.map(([path, screen]) => <Route key={path} path={path} element={<RequireAuth>{screen}</RequireAuth>} />)}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
