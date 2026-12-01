import {
  ColbunActivityIcon,
  ColbunCampIcon,
  ColbunCoffeeIcon,
  ColbunCraftIcon,
  ColbunCultureIcon,
  ColbunFoodIcon,
  ColbunHeritageIcon,
  ColbunMapIcon,
  ColbunNatureIcon,
  ColbunOutdoorsIcon,
  ColbunShopIcon,
  ColbunStayIcon,
  ColbunTextileIcon,
  ColbunViewpointIcon,
  type ColbunIconComponent,
} from './colbun-icons';
import type { Place } from './map-types';

export const businessVisualIcons: Record<string, ColbunIconComponent> = {
  stay: ColbunStayIcon,
  food: ColbunFoodIcon,
  craft: ColbunCraftIcon,
  outdoors: ColbunOutdoorsIcon,
  coffee: ColbunCoffeeIcon,
  shop: ColbunShopIcon,
  camp: ColbunCampIcon,
  textile: ColbunTextileIcon,
};

export const businessCategoryIcons: Record<string, ColbunIconComponent> = {
  Alojamiento: ColbunStayIcon,
  Gastronomía: ColbunFoodIcon,
  Artesanía: ColbunCraftIcon,
  Turismo: ColbunOutdoorsIcon,
  Comercio: ColbunShopIcon,
};

export const interestCategoryIcons: Record<string, ColbunIconComponent> = {
  Mirador: ColbunViewpointIcon,
  Naturaleza: ColbunNatureIcon,
  Patrimonio: ColbunHeritageIcon,
  Plaza: ColbunFoodIcon,
  Actividad: ColbunActivityIcon,
  Cultura: ColbunCultureIcon,
};

export function placeIconComponent(place: Pick<Place, 'kind' | 'category' | 'visual'>): ColbunIconComponent {
  if (place.kind === 'business') {
    return (place.visual ? businessVisualIcons[place.visual] : undefined)
      ?? businessCategoryIcons[place.category]
      ?? ColbunShopIcon;
  }
  return interestCategoryIcons[place.category] ?? ColbunMapIcon;
}

export const businessVisualColorIcons: Record<string, string> = {
  stay: '/icons/color/stay.png',
  food: '/icons/color/food.png',
  craft: '/icons/color/craft.png',
  outdoors: '/icons/color/outdoors.png',
  coffee: '/icons/color/coffee.png',
  shop: '/icons/color/shop.png',
  camp: '/icons/color/camp.png',
  textile: '/icons/color/textile.png',
};

export const businessCategoryColorIcons: Record<string, string> = {
  Alojamiento: '/icons/color/stay.png',
  Gastronomía: '/icons/color/food.png',
  Artesanía: '/icons/color/craft.png',
  Turismo: '/icons/color/outdoors.png',
  Comercio: '/icons/color/shop.png',
};

export const interestCategoryColorIcons: Record<string, string> = {
  Mirador: '/icons/color/viewpoint.png',
  Naturaleza: '/icons/color/nature.png',
  Patrimonio: '/icons/color/heritage.png',
  Plaza: '/icons/color/plaza.png',
  Actividad: '/icons/color/activity.png',
  Cultura: '/icons/color/culture.png',
};

export function placeColorIconUrl(place: Pick<Place, 'kind' | 'category' | 'visual'>): string {
  if (place.kind === 'business') {
    return (place.visual ? businessVisualColorIcons[place.visual] : undefined)
      ?? businessCategoryColorIcons[place.category]
      ?? '/icons/color/shop.png';
  }
  return interestCategoryColorIcons[place.category] ?? '/icons/color/map.png';
}

export function placeMarkerIconHtml(place: Pick<Place, 'kind' | 'category' | 'visual'>): string {
  const src = placeColorIconUrl(place);
  return `<span class="place-marker-badge"><img class="place-marker-icon" src="${src}" width="28" height="28" alt="" decoding="async" /></span>`;
}
