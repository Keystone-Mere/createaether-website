export interface CommercialMarket {
  id: string;
  title: string;
  heading: string;
  image: string;
  alt: string;
  description: string;
  positioning: string;
  placements: string;
  environment: string;
  pilot: string;
  audience: string;
}

export const markets: CommercialMarket[] = [
  {
    id: 'hospitality',
    title: 'Hospitality',
    heading: 'A distinctive sense of arrival.',
    image: 'hotel-lobby.webp',
    alt: 'Illustrative hotel reception with an environmental landscape display',
    description: 'Distinctive arrival experiences for receptions, guest lounges and hotels.',
    positioning: 'Give guests a visual connection to the character of your property. An evolving landscape can complement the architecture and create a consistent visual identity without relying on repeated broadcast content.',
    placements: 'Hotel receptions, resort entrances, guest lounges and quiet communal areas.',
    environment: 'Explore location-inspired imagery, scheduled changes in atmosphere and a motion profile suited to the space.',
    pilot: 'Review viewing distance, operating hours, installation requirements and approved content. Begin with a standard environment; bespoke location work is quoted separately.',
    audience: 'Hotel owners, general managers and interior design teams.',
  },
  {
    id: 'wellness',
    title: 'Wellness',
    heading: 'Atmosphere for quieter spaces.',
    image: 'spa-bamboo-v31.webp',
    alt: 'AI-generated spa lounge concept with a misty bamboo forest on a wall-mounted display',
    description: 'Gentle environmental movement for spas, retreats and quiet spaces.',
    positioning: 'Complement the visual design of a spa or retreat with evolving scenery and a restrained motion profile. The display can operate silently, supporting an environment where sound is managed separately.',
    placements: 'Spa receptions, retreat lounges, pre-treatment waiting areas and communal interiors.',
    environment: 'Explore gentle movement, low-intensity atmosphere and a schedule aligned with opening hours.',
    pilot: 'Assess lighting, viewing conditions, motion intensity and whether audio is appropriate. Confirm any required commercial content rights before adding audio.',
    audience: 'Spa owners, retreat operators and hospitality wellness teams.',
  },
  {
    id: 'workplaces',
    title: 'Workplaces',
    heading: 'A visual identity beyond static screens.',
    image: 'workplace-coast-v31.webp',
    alt: 'AI-generated workplace reception concept with an aerial coastal landscape on a wall-mounted display',
    description: 'A visual identity for offices, receptions and shared interiors.',
    positioning: 'Use reception displays as part of the interior design rather than as another source of repetitive media. Configurable scene states can vary atmosphere throughout the working day.',
    placements: 'Office receptions, visitor lounges, shared commercial interiors and executive waiting areas.',
    environment: 'Explore imagery that complements the building, restrained motion and scheduled operating periods.',
    pilot: 'Agree screen ownership, access, network and procurement requirements. Validate the selected display and player before a multi-site proposal.',
    audience: 'Facilities managers, property operators and workplace design teams.',
  },
  {
    id: 'healthcare',
    title: 'Healthcare waiting spaces',
    heading: 'An alternative to broadcast television.',
    image: 'healthcare-waiting-room.webp',
    alt: 'Illustrative dental waiting room with a modest framed landscape display and upholstered seating',
    description: 'A non-broadcast visual alternative for dental practices, clinics and waiting rooms.',
    positioning: 'Aether provides an ambient visual option for waiting rooms, using evolving scenery instead of rolling news or entertainment. The visual environment is configured for a shared space, without asking patients to interact with the display.',
    placements: 'Independent dental practices, GP surgeries, private clinics and other patient waiting areas.',
    environment: 'Explore unobtrusive movement, nature-inspired imagery and silent operation by default. Avoid flashing effects and assess visual suitability with the venue.',
    pilot: 'Start with one waiting area. Assess an existing screen or quote suitable hardware separately, then agree placement, viewing conditions, motion intensity and staff feedback. No patient information is needed.',
    audience: 'Practice owners, practice managers and clinic operators.',
  },
  {
    id: 'residential-care',
    title: 'Residential care',
    heading: 'Familiar landscapes, shared environments.',
    image: 'residential-care-lounge.webp',
    alt: 'Illustrative residential care lounge with supportive seating and a framed British coastal landscape display',
    description: 'Explore familiar scenery and location-inspired imagery for communal areas.',
    positioning: 'Explore the potential for an environmental display inspired by places that residents recognise, from coastlines and countryside to local landmarks. Aether can provide changing visual atmosphere for communal spaces, with selection and oversight agreed with staff.',
    placements: 'Care home lounges, communal seating areas, retirement living and assisted-living shared spaces.',
    environment: 'Explore familiar geographical themes, gentle motion and scheduled scene changes. Location-specific imagery is subject to feasibility and content rights.',
    pilot: 'Choose a communal location and agree staff oversight, visual preferences and an appropriate motion profile. Assess suitability through staff and resident feedback without collecting resident records or personal images.',
    audience: 'Care home managers, activities teams and residential care operators.',
  },
];

export const marketById: ReadonlyMap<string, CommercialMarket> = new Map(markets.map(market => [market.id, market]));
