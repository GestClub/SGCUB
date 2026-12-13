import { useEffect, useState } from 'react'
import { getConfiguracionGeneral } from '../api/configuracion'

export const DEFAULT_CLUB_NAME = 'Club Universitario de Berisso'

let clubNamePromise = null

const loadClubName = () => {
  if (!clubNamePromise) {
    clubNamePromise = getConfiguracionGeneral()
      .then((configuration) => configuration?.club_nombre || DEFAULT_CLUB_NAME)
      .catch(() => {
        clubNamePromise = null
        return DEFAULT_CLUB_NAME
      })
  }
  return clubNamePromise
}

export default function useClubName() {
  const [clubName, setClubName] = useState(DEFAULT_CLUB_NAME)

  useEffect(() => {
    let active = true
    loadClubName().then((name) => {
      if (active) setClubName(name)
    })
    return () => {
      active = false
    }
  }, [])

  return clubName
}
