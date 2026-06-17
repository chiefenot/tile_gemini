#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import json
import math
import os
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon

def draw_hex_grid(json_path: str, hex_size: float = 1.0, save_path: str = "hex_grid_output.png"):
    """
    Считывает координаты гексагонов и отрисовывает их с помощью matplotlib.
    
    :param json_path: Путь к файлу hex_placement_output.json
    :param hex_size: Радиус гексагона (расстояние от центра до вершины)
    :param save_path: Имя файла для сохранения готового графика
    """
    if not os.path.exists(json_path):
        print(f"Ошибка: Файл {json_path} не найден. Сначала запустите алгоритм размещения.")
        return

    with open(json_path, 'r', encoding='utf-8') as f:
        tiles_data = json.load(f)

    # Карта цветов согласно ТЗ v.1.01-short (HEX форматы)
    color_map = {
        'neutral': {'fill': '#3a3a3c', 'stroke': '#545456', 'text': '#ffffff'},       # root / служебный
        'green': {'fill': '#34c759', 'stroke': '#248a3d', 'text': '#ffffff'},         # school
        'muted orange': {'fill': '#ff9500', 'stroke': '#c77300', 'text': '#ffffff'},  # class
        'blue': {'fill': '#007aff', 'stroke': '#0051a8', 'text': '#ffffff'},          # student + <g:m>
        'pink': {'fill': '#ff2d55', 'stroke': '#bc1b3b', 'text': '#ffffff'},          # student + <g:f>
        'yellow': {'fill': '#ffcc00', 'stroke': '#b89200', 'text': '#000000'}         # bridge
    }

    # Функция перевода осевых координат (q, r) в декартовы (x, y) для flat-topped гексагонов
    def hex_to_pixel(q, r, size):
        x = size * (3/2 * q)
        y = size * (math.sqrt(3) * (r + q/2))
        return x, y

    # Инициализация холста matplotlib
    fig, ax = plt.subplots(figsize=(14, 12), facecolor='#1c1c1e')
    ax.set_facecolor('#1c1c1e')

    # Списки для отслеживания границ графа (для авто-масштабирования холста)
    all_x = []
    all_y = []

    # Рендеринг тайлов
    for tile in tiles_data:
        q, r = tile['q'], tile['r']
        cx, cy = hex_to_pixel(q, r, hex_size)
        
        all_x.append(cx)
        all_y.append(cy)

        # Выбираем цветовую схему
        config = color_map.get(tile['color'], color_map['neutral'])

        # Строим 6 вершин гексагона (flat-topped ориентация: углы 0, 60, 120...)
        vertices = []
        for i in range(6):
            angle_rad = math.radians(60 * i)
            vx = cx + hex_size * math.cos(angle_rad)
            vy = cy + hex_size * math.sin(angle_rad)
            vertices.append((vx, vy))

        # Создаем полигон гексагона и добавляем на холст
        hexagon = Polygon(
            vertices, 
            closed=True, 
            facecolor=config['fill'], 
            edgecolor=config['stroke'], 
            linewidth=1.5,
            zorder=2
        )
        ax.add_patch(hexagon)

        # Форматируем текст метки (выводим короткую часть ID: например, STU_01 вместо SCH_32_G5А_STU_01)
        node_id = tile['id']
        display_label = node_id.split('_')[-1] if len(node_id) > 8 else node_id

        # Рисуем текст в центре гексагона
        ax.text(
            cx, cy, 
            display_label, 
            color=config['text'], 
            fontweight='bold', 
            fontsize=8, 
            ha='center', 
            va='center',
            zorder=3
        )

    # Авто-настройка границ осей с небольшим запасом (отступом)
    if all_x and all_y:
        pad = hex_size * 2
        ax.set_xlim(min(all_x) - pad, max(all_x) + pad)
        ax.set_ylim(min(all_y) - pad, max(all_y) + pad)

    # Отключаем оси координат для чистоты графики
    ax.set_aspect('equal')
    ax.axis('off')
    
    # Сохраняем результат в файл высокого разрешения
    plt.tight_layout()
    plt.savefig(save_path, dpi=300, bbox_inches='tight', facecolor=fig.get_facecolor(), edgecolor='none')
    plt.close()
    
    print(f">> Визуализация успешно сохранена в файл: {save_path}")

if __name__ == "__main__":
    # Пример вызова отрисовщика для файла, который создает Python-скрипт размещения
    draw_hex_grid(json_path='hex_placement_output.json', hex_size=1.0, save_path='hex_grid_output.png')