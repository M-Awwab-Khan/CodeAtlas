import { createFileRoute } from '@tanstack/react-router'
import { SiteHeader } from '../features/landing/site-header'
import { Hero } from '../features/landing/hero'
import { StatsStrip } from '../features/landing/stats-strip'
import { HowItWorks } from '../features/landing/how-it-works'
import { FeatureBento } from '../features/landing/features'
import { PrincipleBand } from '../features/landing/principle'
import { WaitlistSection } from '../features/landing/enlist'
import { SiteFooter } from '../features/landing/footer'

export const Route = createFileRoute('/')({
  component: LandingPage,
})

function LandingPage() {
  return (
    <>
      <SiteHeader />
      <main>
        <Hero />
        <StatsStrip />
        <HowItWorks />
        <FeatureBento />
        <PrincipleBand />
        <WaitlistSection />
      </main>
      <SiteFooter />
    </>
  )
}
