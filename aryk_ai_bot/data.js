const activitiesData = [
  {
    id: 21,
    title: "Научная выставка КРСШЛ 54",
    category: "Наука",
    lat: 43.2622843, // Latitude (Paris example)
    lng: 76.9448921, // Longitude
    date: "2025-12-18",
    description: "Выставка самых интересных научных проектов в нашей школе.",
    reviews: [
      { user: "Назар", rating: 5, comment: "Очень понравилось." },
      {
        user: "Томирис",
        rating: 4,
        comment: "Честно сказать выглядит завораживающе.",
      },
    ],
  },
  {
    id: 22,
    title: "Показ стартапов в КБТУ",
    category: "Бизнес",
    lat: 43.2559545,
    lng: 76.9431312,
    date: "2025-12-18",
    description: "Презентуйте или посмотрите новые проекты здесь!",
    reviews: [
      {
        user: "Charlie",
        rating: 5,
        comment: "Nice as my first place to visit in Kazakhstan!",
      },
    ],
  },
  {
    id: 23,
    title: "Зелёный Казахстан",
    category: "Volunteering",
    date: "2026-01-1",
    lat: 43.257362,
    lng: 76.943001,
    description: "Сделаем Казахстан чище нашими действиями!.",
    reviews: [], // No reviews yet
  },
  // --- ЭКОЛОГИЯ (ECO) ---
  {
    id: 1,
    title: "Эко-субботник: Ботанический сад",
    category: "Eco",
    lat: 43.2205,
    lng: 76.9108,
    date: "2025-12-27",
    description:
      "Ежегодная уборка и посадка деревьев в главном легком города. Сбор у северного входа.",
    reviews: [
      {
        user: "Айгерим",
        rating: 5,
        comment: "Отличная организация, выдали перчатки и мешки.",
      },
      { user: "Ержан", rating: 4, comment: "Было много людей, весело." },
    ],
  },
  {
    id: 2,
    title: "Очистка троп: Алма-Арасан",
    category: "Eco",
    lat: 43.1856,
    lng: 76.895,
    date: "2025-12-30",
    description:
      "Волонтерское движение по очистке горных троп от мусора. Пикник после работы.",
    reviews: [],
  },
  {
    id: 3,
    title: "Green Almaty: Сортировка",
    category: "Eco",
    lat: 43.2351,
    lng: 76.9095,
    date: "2025-12-19",
    description:
      "Мастер-класс по сортировке отходов и переработке пластика возле Атакента.",
    reviews: [
      { user: "EcoWarrior", rating: 5, comment: "Очень полезно для детей." },
    ],
  },
  {
    id: 4,
    title: "Посадка яблонь: Кок-Тобе",
    category: "Eco",
    date: "2025-12-18",
    lat: 43.2335,
    lng: 76.976,
    description: "Восстановление знаменитых яблоневых садов на склонах горы.",
    reviews: [],
  },

  // --- БИЗНЕС И ОФИЦИАЛЬНЫЕ (BUSINESS) ---
  {
    id: 5,
    title: "Almaty Investment Forum",
    category: "Business",
    date: "2025-12-19",
    lat: 43.219277,
    lng: 76.929303, // Ritz-Carlton
    description:
      "Закрытая встреча инвесторов и стартапов в отеле Ritz-Carlton. Вход по приглашениям.",
    reviews: [
      {
        user: "InvestCorp",
        rating: 5,
        comment: "Высокий уровень нетворкинга.",
      },
      { user: "StartupGuy", rating: 3, comment: "Сложно попасть." },
    ],
  },
  {
    id: 6,
    title: "Digital Almaty Summit",
    date: "2025-12-21",
    category: "Business",
    lat: 43.2244,
    lng: 76.9079, // Atakent Expo
    description:
      "Международный форум цифровизации. Участие представителей акимата и IT-гигантов.",
    reviews: [],
  },
  {
    id: 7,
    title: "Бизнес-завтрак: Rixos",
    date: "2025-12-22",
    category: "Business",
    lat: 43.2625,
    lng: 76.9304,
    description:
      "Утренняя встреча предпринимателей МСБ. Обсуждение налогов и логистики.",
    reviews: [
      {
        user: "Марат",
        rating: 4,
        comment: "Вкусный кофе и полезные контакты.",
      },
    ],
  },
  {
    id: 8,
    title: "Встреча Акима с населением",
    date: "2025-12-18",
    category: "Business",
    lat: 43.2383,
    lng: 76.9455, // Akimat area
    description:
      "Официальная отчетная встреча в здании городской администрации.",
    reviews: [],
  },
  {
    id: 9,
    title: "FinTech Conference 2025",
    date: "2025-12-24",
    category: "Business",
    lat: 43.2389,
    lng: 76.9388, // Intercontinental or nearby
    description: "Конференция банковского сектора и блокчейн технологий.",
    reviews: [],
  },

  // --- ТУСОВКИ И РАЗВЛЕЧЕНИЯ (PARTY) ---
  {
    id: 10,
    title: "Apres-Ski Party: Шымбулак",
    category: "Party",
    date: "2025-12-25",
    lat: 43.1283,
    lng: 77.0805,
    description:
      "Вечеринка на высоте 2260м. DJ-сеты, глинтвейн и танцы на снегу.",
    reviews: [
      { user: "SnowBoarder", rating: 5, comment: "Атмосфера огонь!" },
      { user: "Elena", rating: 5, comment: "Лучший вид на закат." },
    ],
  },
  {
    id: 11,
    title: "Summer Vibes: Almaty Arena",
    category: "Party",
    date: "2025-12-26",
    lat: 43.2758,
    lng: 76.8197,
    description: "Крупнейший музыкальный фестиваль под открытым небом.",
    reviews: [],
  },
  {
    id: 12,
    title: "Arbat Street Fest",
    date: "2025-12-27",
    category: "Party",
    lat: 43.2621,
    lng: 76.9413,
    description:
      "Уличные музыканты, танцы и ярмарка ремесленников на Арбате (Жибек Жолы).",
    reviews: [{ user: "Tourist", rating: 4, comment: "Очень колоритно." }],
  },
  {
    id: 13,
    title: "Techno Night: Бар 'Звук'",
    date: "2025-12-28",
    category: "Party",
    lat: 43.256,
    lng: 76.949,
    description: "Андерграунд вечеринка локальных диджеев.",
    reviews: [],
  },
  {
    id: 14,
    title: "Roof Bar Party",
    date: "2025-12-29",
    category: "Party",
    lat: 43.2185,
    lng: 76.9279, // Esentai Mall area
    description: "Коктейльная вечеринка на крыше с видом на горы.",
    reviews: [],
  },

  // --- СПОРТ (SPORTS) ---
  {
    id: 15,
    title: "Almaty Marathon Start",
    date: "2025-12-30",
    category: "Sports",
    lat: 43.238,
    lng: 76.94, // Republic Square
    description:
      "Старт ежегодного международного марафона. Дистанции: 10, 21, 42 км.",
    reviews: [
      {
        user: "RunRun",
        rating: 5,
        comment: "Сложнейшая трасса, но вид того стоит.",
      },
    ],
  },
  {
    id: 16,
    title: "Йога на Медеу",
    date: "2025-12-31",
    category: "Sports",
    lat: 43.1574,
    lng: 77.059,
    description:
      "Массовое занятие йогой на высокогорном катке. Вход свободный.",
    reviews: [],
  },
  {
    id: 17,
    title: "Велопробег",
    date: "2025-12-22",
    category: "Sports",
    lat: 43.215,
    lng: 76.89, // Al-Farabi ave
    description: "Утренний велопробег по проспекту Аль-Фараби.",
    reviews: [],
  },

  // --- КУЛЬТУРА (CULTURE) ---
  {
    id: 18,
    title: "Выставка: Музей Кастеева",
    date: "2026-01-05",
    category: "Culture",
    lat: 43.2366,
    lng: 76.9177,
    description: "Современное искусство Казахстана. Новая экспозиция.",
    reviews: [{ user: "ArtLover", rating: 5, comment: "Вдохновляет." }],
  },
  {
    id: 19,
    title: "Опера 'Абай'",
    date: "2025-12-20",
    category: "Culture",
    lat: 43.2483,
    lng: 76.9463,
    description: "Классическая постановка в ГАТОБ им. Абая. Дресс-код.",
    reviews: [],
  },
  {
    id: 20,
    title: "Лекция: SmArt Point",
    date: "2025-12-19",
    category: "Culture",
    lat: 43.234,
    lng: 76.9099,
    description: "Открытая лекция об урбанистике и истории города.",
    reviews: [],
  },
];
